-- =====================================================================
-- WAF API rate limit review (OSDEV-2138, OSDEV-3614).
-- Runbook: doc/ops/waf_rate_limit_runbook.md
--
-- Replays both rate rules against the CloudFront logs of the last 90 days
-- to see WHICH IPs go (or would go) over the limits, and how much. Used to
-- check a limit before changing it, and for the quarterly review together
-- with the WAF logs (which only contain blocked requests).
--
--   ApiRateLimitPerIp      all /api/ requests            limit 2,000 / 5 min
--   ApiRateLimitAnonPerIp  /api/ requests without token  limit   500 / 5 min
--
-- CloudFront logs don't include the Authorization header, so the anonymous
-- rule is approximated with requests that carry the website referrer. That
-- misses anonymous clients that send no website referrer (e.g. scripts
-- calling the API directly), so the anonymous replay can undercount. For
-- who was actually blocked, use the WAF logs (runbook, Step 2); the replay
-- is for trying out a limit before changing it.
--
-- 429s: since the rate rules block (OSDEV-3614), a 429 in the CloudFront
-- logs is either Django's throttle or a WAF block. No field here is
-- confirmed to tell them apart (result_type might; check it against the
-- WAF logs before relying on it), so the *_429 columns count both. The WAF
-- logs give the WAF-blocked count per IP (runbook, Step 2); subtract it to
-- get Django's share.
--
-- Table: osh_prd_cdn_logs (osh_<env>_cdn_logs for other environments).
-- Each full scan of the CDN logs costs a few cents; step 0 runs it once.
-- =====================================================================


-- ---------------------------------------------------------------------
-- 0. One-time snapshot of the last 90 days (/api/ only) -> Parquet.
--    DROP TABLE osh_prd_api_requests_waf_review when done.
-- ---------------------------------------------------------------------
CREATE TABLE osh_prd_api_requests_waf_review
WITH (format = 'PARQUET', parquet_compression = 'SNAPPY') AS
SELECT CAST(concat(CAST("date" AS varchar), ' ', "time") AS timestamp) AS ts,
       request_ip,
       method,
       uri,
       status,
       result_type,
       user_agent,
       referrer,
       (referrer LIKE 'https://opensupplyhub.org/%')                    AS is_web_app
FROM osh_prd_cdn_logs
WHERE "date" >= current_date - INTERVAL '90' DAY
  AND host_header = 'opensupplyhub.org'
  AND lower(coalesce(try(url_decode(uri)), uri)) LIKE '/api/%';


-- ---------------------------------------------------------------------
-- How queries 1 and 2 replay the rules: for every request, count the
-- requests the same IP sent in the 5 minutes up to and including it (a
-- trailing window per request, like WAF's look-back over the evaluation
-- window). The request would have been blocked when that count is over
-- the limit. Because the window is anchored on each request's timestamp,
-- bursts that straddle minute boundaries are counted in full.
-- WAF itself re-evaluates about every 10 seconds and reacts with a short
-- delay, so its real numbers are approximate and usually a bit lower.
-- CloudFront logs have 1-second timestamps, so the window is the 300
-- seconds ending at the request (INTERVAL '299' SECOND PRECEDING plus the
-- request's own second). Requests in the same second are ordered
-- arbitrarily so each one only counts the requests up to itself.
-- ---------------------------------------------------------------------

-- ---------------------------------------------------------------------
-- 1. Daily requests each rule would have blocked (replay).
--    Compare with CloudWatch BlockedRequests (CountedRequests in Count
--    mode) per rule per day (scripts/waf_count_review_cli.sh).
--    For the all-requests rule they should be close. The anonymous replay
--    can be lower than WAF (see the header), so a close match only means
--    the approximation held for that period.
-- ---------------------------------------------------------------------
WITH params AS (
    SELECT 2000 AS all_limit, 500 AS anon_limit
),
scoped AS (
    SELECT 'ApiRateLimitPerIp' AS rule_name, request_ip, ts
    FROM osh_prd_api_requests_waf_review
    UNION ALL
    SELECT 'ApiRateLimitAnonPerIp', request_ip, ts
    FROM osh_prd_api_requests_waf_review WHERE is_web_app
),
trailing AS (
    SELECT rule_name, request_ip, ts,
           count(*) OVER (PARTITION BY rule_name, request_ip ORDER BY ts
                          RANGE BETWEEN INTERVAL '299' SECOND PRECEDING AND CURRENT ROW)
         - count(*) OVER (PARTITION BY rule_name, request_ip, ts)
         + row_number() OVER (PARTITION BY rule_name, request_ip, ts ORDER BY ts) AS n_5min
    FROM scoped
),
judged AS (
    SELECT t.rule_name, t.request_ip, t.ts, t.n_5min,
           t.n_5min > CASE t.rule_name WHEN 'ApiRateLimitPerIp' THEN p.all_limit
                                       ELSE p.anon_limit END AS over_limit
    FROM trailing t
    CROSS JOIN params p
)
SELECT date(ts)                                                 AS day_utc,
       rule_name,
       count_if(over_limit)                                     AS requests_would_block,
       count(DISTINCT CASE WHEN over_limit THEN request_ip END) AS ips
FROM judged
GROUP BY 1, 2
HAVING count_if(over_limit) > 0
ORDER BY 1, 2;


-- ---------------------------------------------------------------------
-- 2. MAIN LIST: every IP that went over a limit, with a profile to
--    classify it (automation vs. real user / customer).
--
--    How to read it:
--      pct_web_app ~100      browser / website path (or a script faking it)
--      pct_web_app ~0        API client (token or scripted)
--      pct_429 high          Django (or, since OSDEV-3614, the WAF rule)
--                            was already rejecting it; see the header
--      many sample UAs, bare "Mozilla/5.0", curl, python, Headless...
--                            automation
--    Look up the owner of unclear IPs (whois / ASN): cloud provider
--    ranges are almost always automation; a company or university
--    network may be a customer or partner -> exemption candidate.
-- ---------------------------------------------------------------------
WITH params AS (
    SELECT 2000 AS all_limit, 500 AS anon_limit
),
scoped AS (
    SELECT 'ApiRateLimitPerIp' AS rule_name, request_ip, ts
    FROM osh_prd_api_requests_waf_review
    UNION ALL
    SELECT 'ApiRateLimitAnonPerIp', request_ip, ts
    FROM osh_prd_api_requests_waf_review WHERE is_web_app
),
trailing AS (
    SELECT rule_name, request_ip, ts,
           count(*) OVER (PARTITION BY rule_name, request_ip ORDER BY ts
                          RANGE BETWEEN INTERVAL '299' SECOND PRECEDING AND CURRENT ROW)
         - count(*) OVER (PARTITION BY rule_name, request_ip, ts)
         + row_number() OVER (PARTITION BY rule_name, request_ip, ts ORDER BY ts) AS n_5min
    FROM scoped
),
judged AS (
    SELECT t.rule_name, t.request_ip, t.ts, t.n_5min,
           t.n_5min > CASE t.rule_name WHEN 'ApiRateLimitPerIp' THEN p.all_limit
                                       ELSE p.anon_limit END AS over_limit
    FROM trailing t
    CROSS JOIN params p
),
offenders AS (
    SELECT request_ip,
           count_if(over_limit AND rule_name = 'ApiRateLimitPerIp')     AS blocked_by_all_rule,
           count_if(over_limit AND rule_name = 'ApiRateLimitAnonPerIp') AS blocked_by_anon_rule,
           count(DISTINCT CASE WHEN over_limit
                 THEN date_trunc('minute', ts) END)                     AS minutes_over,
           count(DISTINCT CASE WHEN over_limit THEN date(ts) END)       AS days_over,
           max(CASE WHEN rule_name = 'ApiRateLimitPerIp' THEN n_5min END) AS peak_5min,
           min(CASE WHEN over_limit THEN ts END)                        AS first_over_utc,
           max(CASE WHEN over_limit THEN ts END)                        AS last_over_utc
    FROM judged
    GROUP BY 1
    HAVING count_if(over_limit) > 0
),
profile AS (
    SELECT request_ip,
           count(*)                                                AS total_requests,
           count(DISTINCT date(ts))                                AS active_days,
           round(100.0 * count_if(is_web_app) / count(*), 1)       AS pct_web_app,
           round(100.0 * count_if(result_type IN ('Hit', 'RefreshHit')) / count(*), 1)
                                                                   AS pct_cache_hit,
           round(100.0 * count_if(status = 429) / count(*), 1)     AS pct_429,
           count(DISTINCT user_agent)                              AS distinct_user_agents,
           arbitrary(coalesce(try(url_decode(user_agent)), user_agent)) AS sample_user_agent,
           approx_most_frequent(3, regexp_extract(uri, '^/api/(v1/)?[^/]+'), 1000)
                                                                   AS top_endpoints
    FROM osh_prd_api_requests_waf_review
    WHERE request_ip IN (SELECT request_ip FROM offenders)
    GROUP BY 1
)
SELECT o.request_ip,
       o.blocked_by_all_rule,
       o.blocked_by_anon_rule,
       o.minutes_over,
       o.days_over,
       o.peak_5min,
       o.first_over_utc,
       o.last_over_utc,
       p.total_requests,
       p.active_days,
       p.pct_web_app,
       p.pct_cache_hit,
       p.pct_429,
       p.distinct_user_agents,
       p.sample_user_agent,
       p.top_endpoints
FROM offenders o
JOIN profile p ON p.request_ip = o.request_ip
ORDER BY greatest(o.blocked_by_all_rule, o.blocked_by_anon_rule) DESC;


-- ---------------------------------------------------------------------
-- 3. DENYLIST CANDIDATES: heavy, persistent clients, whether or not they
--    go over the rate limits (steady scrapers stay just under them).
--    An IP is listed when it has:
--      * at least min_requests /api/ requests in the period, AND
--      * activity on at least min_active_days days, AND
--      * either at least min_share_429 of its requests rejected with 429
--        (Django or WAF; see the header), or an average of at least
--        min_per_active_day requests per active day.
--    The values are internal and kept out of this public repository: copy
--    them into params below from "Denylist candidate criteria" in the
--    OSDEV-3614 runbook comment in Jira. The query doesn't run until the
--    placeholders are replaced.
--    These still need a human decision before going on the denylist.
-- ---------------------------------------------------------------------
WITH params AS (
    SELECT <min_requests>       AS min_requests,
           <min_active_days>    AS min_active_days,
           <min_share_429>      AS min_share_429,       -- a fraction, e.g. 0.25
           <min_per_active_day> AS min_per_active_day
)
SELECT request_ip,
       count(*)                                                AS total_requests,
       count(DISTINCT date(ts))                                AS active_days,
       round(1.0 * count(*) / count(DISTINCT date(ts)))        AS avg_per_active_day,
       round(100.0 * count_if(status = 429) / count(*), 1)     AS pct_429,
       round(100.0 * count_if(is_web_app) / count(*), 1)       AS pct_web_app,
       count(DISTINCT user_agent)                              AS distinct_user_agents,
       arbitrary(coalesce(try(url_decode(user_agent)), user_agent))                       AS sample_user_agent,
       approx_most_frequent(3, regexp_extract(uri, '^/api/(v1/)?[^/]+'), 1000)
                                                               AS top_endpoints
FROM osh_prd_api_requests_waf_review
CROSS JOIN params p
GROUP BY request_ip, p.min_requests, p.min_active_days, p.min_share_429, p.min_per_active_day
HAVING count(*) >= p.min_requests
   AND count(DISTINCT date(ts)) >= p.min_active_days
   AND (count_if(status = 429) >= p.min_share_429 * count(*)
        OR count(*) >= p.min_per_active_day * count(DISTINCT date(ts)))
ORDER BY total_requests DESC
LIMIT 100;


-- ---------------------------------------------------------------------
-- 4. Drill-down for one IP (replace the address): busiest minutes and
--    the endpoints behind them.
-- ---------------------------------------------------------------------
-- 4a. Requests per minute, busiest first
SELECT date_trunc('minute', ts) AS minute_utc,
       count(*)                 AS requests,
       count_if(status = 429)   AS status_429,
       count_if(is_web_app)     AS web_app_requests
FROM osh_prd_api_requests_waf_review
WHERE request_ip = '203.0.113.10'
GROUP BY 1
ORDER BY requests DESC
LIMIT 30;

-- 4b. Endpoints (numeric IDs and OS IDs collapsed)
SELECT method,
       regexp_replace(
           regexp_replace(uri, '/[A-Z]{2}[0-9]{7}[A-Z0-9]{6}(/|$)', '/{os_id}$1'),
           '/[0-9]+(/|$)', '/{id}$1')                                  AS endpoint,
       count(*)                                                       AS requests,
       count_if(status = 429)                                         AS status_429
FROM osh_prd_api_requests_waf_review
WHERE request_ip = '203.0.113.10'
GROUP BY 1, 2
ORDER BY requests DESC
LIMIT 30;


-- ---------------------------------------------------------------------
-- 5. Denylist entries: are they still sending requests?
--    Historical source for the quarterly clean-up when the WAF logs don't
--    cover the full 90 days yet (runbook, Step 4). Reads the CloudFront
--    log table directly (all paths, last 90 days), not the /api/ snapshot,
--    because the denylist blocks every request. Requests WAF blocked still
--    appear here, with status 403.
--    Put the denylist entries to check in the IN list (single IPs, without
--    the /32). For an IPv6 /64 entry, add a LIKE on its first four groups,
--    e.g. OR request_ip LIKE '2001:db8:1:2:%' (works for the usual fully
--    written prefix; check the drill-down if the address is compressed).
--    An entry with no row here had no requests in the 90 days.
-- ---------------------------------------------------------------------
SELECT request_ip,
       count(*)                    AS requests,
       count_if(status = 403)      AS status_403,
       min("date")                 AS first_seen,
       max("date")                 AS last_seen
FROM osh_prd_cdn_logs
WHERE "date" >= current_date - INTERVAL '90' DAY
  AND host_header = 'opensupplyhub.org'
  AND (request_ip IN ('203.0.113.10', '203.0.113.11'))
GROUP BY 1
ORDER BY last_seen DESC;
