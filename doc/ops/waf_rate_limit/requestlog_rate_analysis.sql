-- =====================================================================
-- WAF API rate limit review: per-customer API usage from Django's
-- api_requestlog (Postgres). Runbook: doc/ops/waf_rate_limit_runbook.md
--
-- What this table contains:
--   * One row per TOKEN-authenticated request that reached Django
--     (RequestLogMiddleware), including requests Django throttled (429).
--   * NOT included: web-app / session traffic, anonymous traffic, and
--     anything CloudFront served from cache. So these numbers are a
--     LOWER BOUND of what WAF would count for each customer.
--   * Keyed by user, not IP. WAF counts per IP, so one user spread over
--     several IPs looks smaller to WAF, and several users behind one IP
--     look bigger. Use the Athena queries for the per-IP view.
--
-- "peak_5min" is the most requests a user sent in any 5 minutes: for every
-- request, the requests in the 5 minutes up to and including it (a
-- trailing window anchored on each request's timestamp, like WAF's
-- look-back over evaluation_window_sec = 300). Bursts that straddle
-- minute boundaries are counted in full. The frame stops 1 microsecond
-- short of 5 minutes so the window is (t - 300 s, t]. "peak_1min" works
-- the same way over 1 minute.
--
-- Run on a read replica if possible. created_at is indexed, so keep the
-- date filter; widen or narrow '90 days' as needed.
-- =====================================================================


-- ---------------------------------------------------------------------
-- Q1. Per-user observed peaks vs configured Django limits
--     One row per user with token traffic in the window.
--     *_per_5min columns convert the configured rate into WAF terms.
-- ---------------------------------------------------------------------
WITH reqs AS (
    SELECT user_id, created_at, response_code,
           count(*) OVER w5 AS n_5min,
           count(*) OVER w1 AS n_1min
    FROM api_requestlog
    WHERE created_at >= now() - interval '90 days'
    WINDOW w5 AS (PARTITION BY user_id ORDER BY created_at
                  RANGE BETWEEN interval '299.999999 seconds' PRECEDING AND CURRENT ROW),
           w1 AS (PARTITION BY user_id ORDER BY created_at
                  RANGE BETWEEN interval '59.999999 seconds' PRECEDING AND CURRENT ROW)
),
stats AS (
    SELECT user_id,
           count(*)                                    AS total_requests,
           count(*) FILTER (WHERE response_code = 429) AS total_429,
           max(n_1min)                                 AS peak_1min,
           max(n_5min)                                 AS peak_5min
    FROM reqs
    GROUP BY 1
),
day_stats AS (
    SELECT user_id, max(n) AS peak_day, count(*) AS active_days
    FROM (SELECT user_id, date_trunc('day', created_at) AS day, count(*) AS n
          FROM reqs GROUP BY 1, 2) d
    GROUP BY 1
)
SELECT u.id                                   AS user_id,
       u.email,
       c.name                                 AS contributor,
       u.burst_rate,
       u.sustained_rate,
       u.data_upload_rate,
       round(split_part(u.burst_rate, '/', 1)::numeric * 300 /
             CASE split_part(u.burst_rate, '/', 2)
                  WHEN 'second' THEN 1 WHEN 'minute' THEN 60
                  WHEN 'hour' THEN 3600 WHEN 'day' THEN 86400 END)
                                              AS burst_limit_per_5min,
       round(split_part(u.sustained_rate, '/', 1)::numeric * 300 /
             CASE split_part(u.sustained_rate, '/', 2)
                  WHEN 'second' THEN 1 WHEN 'minute' THEN 60
                  WHEN 'hour' THEN 3600 WHEN 'day' THEN 86400 END, 1)
                                              AS sustained_avg_per_5min,
       s.total_requests,
       d.active_days,
       s.peak_1min,
       s.peak_5min,
       d.peak_day,
       s.total_429                            AS throttled_by_django
FROM stats s
JOIN day_stats d            USING (user_id)
JOIN api_user u             ON u.id = s.user_id
LEFT JOIN api_contributor c ON c.admin_id = u.id
ORDER BY s.peak_5min DESC;


-- ---------------------------------------------------------------------
-- Q2. Distribution of per-user 5-minute peaks + how many API users a
--     per-IP limit at each threshold could touch (if each user used a
--     single IP). Pick a threshold that leaves almost everyone untouched
--     except the users you plan to exempt.
-- ---------------------------------------------------------------------
WITH reqs AS (
    SELECT user_id,
           count(*) OVER (PARTITION BY user_id ORDER BY created_at
                          RANGE BETWEEN interval '299.999999 seconds' PRECEDING AND CURRENT ROW) AS n_5min
    FROM api_requestlog
    WHERE created_at >= now() - interval '90 days'
),
per_user AS (
    SELECT user_id, max(n_5min) AS peak_5min FROM reqs GROUP BY 1
)
SELECT count(*)                                                  AS api_users,
       percentile_disc(0.50) WITHIN GROUP (ORDER BY peak_5min)   AS p50,
       percentile_disc(0.90) WITHIN GROUP (ORDER BY peak_5min)   AS p90,
       percentile_disc(0.99) WITHIN GROUP (ORDER BY peak_5min)   AS p99,
       max(peak_5min)                                            AS max,
       count(*) FILTER (WHERE peak_5min > 1000)                  AS over_1k,
       count(*) FILTER (WHERE peak_5min > 2000)                  AS over_2k,
       count(*) FILTER (WHERE peak_5min > 5000)                  AS over_5k,
       count(*) FILTER (WHERE peak_5min > 10000)                 AS over_10k,
       count(*) FILTER (WHERE peak_5min > 20000)                 AS over_20k,
       count(*) FILTER (WHERE peak_5min > 50000)                 AS over_50k
FROM per_user;


-- ---------------------------------------------------------------------
-- Q3. Limit tiers: who is configured with what, and do they use it?
--     Covers ALL users with non-default limits (also those with no
--     traffic in the window), so you can see e.g. whether the
--     10000/second account is actually active before exempting it.
--     Defaults from settings.py: burst 100/minute, sustained 10000/day,
--     data_upload 30/minute.
-- ---------------------------------------------------------------------
WITH reqs AS (
    SELECT user_id,
           count(*) OVER (PARTITION BY user_id ORDER BY created_at
                          RANGE BETWEEN interval '299.999999 seconds' PRECEDING AND CURRENT ROW) AS n_5min
    FROM api_requestlog
    WHERE created_at >= now() - interval '90 days'
),
per_user AS (
    SELECT user_id, max(n_5min) AS peak_5min FROM reqs GROUP BY 1
)
SELECT u.burst_rate,
       u.sustained_rate,
       count(*)                                     AS users,
       count(p.user_id)                             AS active_users,
       max(p.peak_5min)                             AS max_peak_5min,
       string_agg(u.email, ', ' ORDER BY p.peak_5min DESC NULLS LAST)
                                                    AS users_by_peak
FROM api_user u
LEFT JOIN per_user p ON p.user_id = u.id
WHERE u.burst_rate      <> '100/minute'
   OR u.sustained_rate  <> '10000/day'
   OR u.data_upload_rate <> '30/minute'
   OR p.user_id IS NOT NULL
GROUP BY 1, 2
ORDER BY max_peak_5min DESC NULLS LAST;


-- ---------------------------------------------------------------------
-- Q4. Drill-down for one user: busiest 5-minute windows and the
--     endpoints behind them. Replace :user_id (psql: \set user_id 123).
-- ---------------------------------------------------------------------
-- 4a. Top 20 busiest 5-minute windows (one row per window end, to the
--     second)
WITH reqs AS (
    SELECT created_at,
           count(*) OVER (ORDER BY created_at
                          RANGE BETWEEN interval '299.999999 seconds' PRECEDING AND CURRENT ROW) AS n_5min
    FROM api_requestlog
    WHERE created_at >= now() - interval '90 days'
      AND user_id = :user_id
)
SELECT date_trunc('second', created_at) AS window_end,
       max(n_5min)                      AS n_5min
FROM reqs
GROUP BY 1
ORDER BY n_5min DESC
LIMIT 20;

-- 4b. Endpoints (numeric IDs and OS IDs collapsed so they group together)
SELECT method,
       regexp_replace(
           regexp_replace(split_part(path, '?', 1),
                          '/[A-Z]{2}[0-9]{7}[A-Z0-9]{6}(/|$)', '/{os_id}\1', 'g'),
           '/[0-9]+(/|$)', '/{id}\1', 'g')      AS endpoint,
       count(*)                                 AS requests,
       count(*) FILTER (WHERE response_code = 429) AS throttled
FROM api_requestlog
WHERE created_at >= now() - interval '90 days'
  AND user_id = :user_id
GROUP BY 1, 2
ORDER BY requests DESC
LIMIT 30;
