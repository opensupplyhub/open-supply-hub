# WAF API rate limiting: denylist updates and quarterly review

The CloudFront web ACL (`deployment/terraform/waf.tf`) has two rate-based rules on `/api/` requests, counted per source IP over 5 minutes:

| Rule | Counts | Limit variable |
|---|---|---|
| `ApiRateLimitPerIp` | every `/api/` request | `waf_api_rate_limit_per_ip` |
| `ApiRateLimitAnonPerIp` | `/api/` requests without an `Authorization: Token` header (anonymous, including logged-in website users, whose session WAF can't verify) | `waf_api_anon_rate_limit_per_ip` |

A blocked request gets `429` with `{"detail": "Request was throttled."}`. The action (`count` or `block`) is set per environment with `waf_rate_limit_action`.

**Known risk: logged-in website users count as anonymous.** The website calls the API without a token, and WAF can't verify a Django session (a `sessionid` cookie check could be faked to skip the rule). So a heavy logged-in user can hit the 500-request limit and get 429s for a few minutes. In the three-week Count review this would have hit two users, for 1–3 minutes each. It was accepted in OSDEV-3614. If it starts happening often, see "Real users being blocked" in Step 6.

There are two IP lists, both kept in Secrets Manager as JSON lists of CIDRs:
- **Denylist:** IPs that are always blocked.
- **Exemption list:** IPs the rate rules skip.

Background and decisions: [OSDEV-2138](https://opensupplyhub.atlassian.net/browse/OSDEV-2138) (rules) and [OSDEV-3614](https://opensupplyhub.atlassian.net/browse/OSDEV-3614) (Count-mode review, switch to Block).

## Where everything is (Production account)

| What | Where |
|---|---|
| WAF rules and IP sets, CloudWatch WAF metrics, WAF logs | **us-east-1** (CloudFront scope). Log group: `aws-waf-logs-opensupplyhub-production` (365-day retention; only blocked requests are logged, plus counted ones while `waf_rate_limit_action` is `count`) |
| CloudFront access logs (Athena table `osh_prd_cdn_logs`), Secrets Manager | **eu-west-1** |
| Per-customer API usage | Django table `api_requestlog`, via the SSM tunnel to the production database (`deployment/ssm/ssm_tunnel.sh`) |
| Denylist secret | `oshub/production/ip-denylist` |
| Exemption secret | name set in `waf_rate_limit_exempt_ips_secret_name`. Not set until the first exemption is needed: the secret has to be created first (see "Exempt an IP from the rate rules") |
| Exemption IP sets | `production-rate-limit-exempt-ipv4-ipset` and `-ipv6-ipset`. They always exist while rate limiting is on, empty until the first exemption |
| Tools | `scripts/waf_count_review_cli.sh`, `doc/ops/waf_rate_limit/athena_waf_review.sql`, `doc/ops/waf_rate_limit/requestlog_rate_analysis.sql`, `scripts/waf_rate_limit_test/waf_rate_limit_test.py` |

## Update the IP denylist

The WAF IP set is built from the secret **when Terraform applies**. So:
1. Update the secret **before** the Production infrastructure deploy.
2. If you update it after the deploy, re-run the Production infrastructure deploy so the IP set picks it up.

```bash
S=oshub/production/ip-denylist
R=eu-west-1

# 1. Download the current list
aws secretsmanager get-secret-value --secret-id "$S" --region "$R" \
  --query SecretString --output text > denylist.json

# 2a. Add entries (single IPv4 = /32, single IPv6 = /128, an IPv6 network = /64)
jq '. + ["203.0.113.10/32", "2001:db8:1:2::/64"] | unique' denylist.json > denylist.new.json
# 2b. Or remove entries
# jq '. - ["203.0.113.10/32"]' denylist.json > denylist.new.json

# 3. Check: only the intended lines changed, and every entry is a CIDR
diff denylist.json denylist.new.json
jq -e 'all(.[]; test("^([0-9]{1,3}\\.){3}[0-9]{1,3}/[0-9]{1,2}$") or test("^[0-9a-fA-F:]+/[0-9]{1,3}$"))' denylist.new.json

# 4. Upload, then clean up
aws secretsmanager put-secret-value --secret-id "$S" --region "$R" \
  --secret-string file://denylist.new.json
rm denylist.json denylist.new.json
```

After the deploy, check the IPs are in the IP set: AWS WAF → **IP sets** (region **Global (CloudFront)**) → `production-denylist-ipv4-ipset`. The first IPv6 entry also creates `production-denylist-ipv6-ipset` and a `BlockDenylistedIPv6` rule.

**Emergency block** (takes effect in seconds, no deploy): add the IP in the console to the same IP set. **Also add it to the secret**, or the next Terraform apply removes it.

## Exempt an IP from the rate rules

Exempt IPs skip both rate rules, but not the denylist. Use this for a customer or partner that is being blocked (Step 6).

**Emergency un-block** (takes effect in seconds, no deploy): AWS WAF → **IP sets** (region **Global (CloudFront)**) → `production-rate-limit-exempt-ipv4-ipset` (or `-ipv6-ipset`) → add the IP. **Then make it permanent** as below, or the next Terraform apply removes it. If a whole group of users is being blocked, use the rollback at the end of this page instead.

**Permanent exemption.** The exemption list lives in its own secret, which works like the denylist secret, with one difference: **it doesn't exist until the first exemption.** Terraform reads the secret named in `waf_rate_limit_exempt_ips_secret_name` when it plans. If that names a secret that doesn't exist, the plan fails, and so does the whole environment's deploy, not just WAF. So the first time:

1. **Create the secret** (eu-west-1), with the IPs as a JSON list of CIDRs:

   ```bash
   aws secretsmanager create-secret --region eu-west-1 \
     --name oshub/production/waf-rate-limit-exempt-ips \
     --description "IPs exempt from the WAF API rate-based rules (OSDEV-3614)" \
     --secret-string '["203.0.113.10/32"]'
   ```

2. **Then** set `waf_rate_limit_exempt_ips_secret_name = "oshub/production/waf-rate-limit-exempt-ips"` in `terraform-production.tfvars`, and deploy.

After that, change the list with the same commands as the denylist (download, `jq`, check, upload, deploy), using this secret's name.

## Quarterly review (every 3 months)

Scrapers change IPs and behaviour, so every quarter:
- check what the rate rules blocked,
- find new persistent scrapers that stay under the limits,
- clean stale denylist entries,
- confirm no customer is being blocked.

Open a Jira ticket for each review and record the results there, not in this repository. The IP addresses involved shouldn't be committed.

### Step 1: Totals per rule (CLI)

```bash
ENVIRONMENT=Production ./scripts/waf_count_review_cli.sh
```

This prints the web ACL's rules, then per day for the last 90 days (set `START=` for another window):
- `BlockedRequests` for both rate rules and the denylist rules,
- the IPs over a limit right now.

Note the totals and the spike days.

### Step 2: Who the rate rules blocked (WAF logs)

In CloudWatch → **Logs Insights** (us-east-1), choose log group `aws-waf-logs-opensupplyhub-production`, set the time range to the last 90 days, and run:

```
fields httpRequest.clientIp as ip, terminatingRuleId as rule
| filter terminatingRuleId like /ApiRateLimit/
| stats count(*) as blocked, earliest(@timestamp) as first_seen, latest(@timestamp) as last_seen by ip, rule
| sort blocked desc
| limit 100
```

Since the rate rules block, a WAF block also appears as a `429` in the CloudFront logs, just like Django's throttle. These logs are what tell the two apart: use them for the WAF share of an IP's 429s in step 3.

**Blocked requests that carried an API token**, i.e. possible customers. Any result here needs a closer look. The token value is redacted in the logs, but the header name is kept.

```
fields httpRequest.clientIp as ip
| filter terminatingRuleId like /ApiRateLimit/
| filter @message like /(?i)"name":"authorization"/
| stats count(*) as blocked by ip
| sort blocked desc
```

**Profile one IP** (paths, user agent in the headers):

```
fields @timestamp, terminatingRuleId, httpRequest.uri, httpRequest.headers
| filter httpRequest.clientIp = "203.0.113.10"
| sort @timestamp desc
| limit 50
```

### Step 3: Persistent scrapers that stay under the limits (Athena)

The WAF logs only contain blocked requests, so clients that stay just under the limits only show up in the CloudFront logs. In Athena (eu-west-1, database `default`), run `doc/ops/waf_rate_limit/athena_waf_review.sql`:
1. **Step 0:** copies the last 90 days of `/api/` traffic into a small Parquet table. Each full scan of the CloudFront logs costs a few cents.
2. **Query 3:** lists the **denylist candidates**: at least 10,000 requests over at least 5 days, and either mostly 429s or 1,000+ requests a day. A 429 here can come from Django or from the WAF rule. For an IP that the rate rules also blocked, subtract its WAF blocks from step 2 to see how much Django rejected.
3. **Status codes per IP** (below), to tell an API customer apart from a scraper. Mostly 200s with no website referrer means an API-token client.
4. **Optional, queries 1 and 2:** replay both rules over the same days. Use them to check how a new limit would behave before changing it. The anonymous replay is an approximation: CloudFront logs have no `Authorization` header, so it counts website-referrer requests and misses anonymous clients without one. It can undercount; the WAF logs (step 2) are the record of who was actually blocked.
5. **Finish with** `DROP TABLE osh_prd_api_requests_waf_review;`.

```sql
SELECT request_ip, status, count(*) AS requests
FROM osh_prd_api_requests_waf_review
WHERE request_ip IN ('203.0.113.10', '203.0.113.11')
GROUP BY 1, 2
ORDER BY 1, 3 DESC;
```

### Step 4: Clean stale denylist entries

An entry can be removed when it has been quiet for a **full 90 days**: no requests from it at all. Two things must be true before you remove it:

1. **The entry has been on the list for at least 90 days.** An entry added more recently hasn't been observed for a full window yet. Find the date in the review ticket that added it, or in the secret's version history:

   ```bash
   S=oshub/production/ip-denylist
   R=eu-west-1
   ENTRY="203.0.113.10/32"
   aws secretsmanager list-secret-version-ids --secret-id "$S" --region "$R" --include-deprecated \
     --query 'sort_by(Versions, &CreatedDate)[].[CreatedDate, VersionId]' --output text |
   while read -r created id; do
     if aws secretsmanager get-secret-value --secret-id "$S" --region "$R" --version-id "$id" \
          --query SecretString --output text 2>/dev/null | grep -qF "\"$ENTRY\""; then
       echo "$ENTRY is in the oldest kept version that has it, created $created"
       break
     fi
   done
   ```

   Secrets Manager only keeps a limited number of old versions, so the date it prints can be later than the real one. That errs on the side of keeping the entry.

2. **The data source covers the whole 90 days.** "No results" only proves the entry was quiet if the source has data for the entire window.

   - **WAF logs** only exist from the release that enabled them (OSDEV-3614), so check when the log group started:

     ```bash
     ms=$(aws logs describe-log-groups --region us-east-1 \
       --log-group-name-prefix aws-waf-logs-opensupplyhub-production \
       --query 'logGroups[0].creationTime' --output text)
     date -u -d "@$((ms / 1000))"   # macOS: date -u -r $((ms / 1000))
     ```

     If that's **90 days ago or more**, run this in Logs Insights over the last 90 days:

     ```
     fields httpRequest.clientIp as ip
     | filter terminatingRuleId like /BlockDenylisted/
     | stats count(*) as blocked, latest(@timestamp) as last_seen by ip
     | sort blocked desc
     ```

   - **If the WAF logs cover less than 90 days**, use the CloudFront access logs instead. They go back much further, and a request WAF blocked still appears there, with status `403`. Run query 5 of `doc/ops/waf_rate_limit/athena_waf_review.sql` with the entries you want to check. It reads the full log table for the last 90 days (all paths, not just `/api/`), because the denylist blocks every request.

Then decide, entry by entry:

| Entry on the list ≥ 90 days? | Source covers 90 days? | Requests in the window? | Action |
|---|---|---|---|
| Yes | Yes | None | **Remove** it, as described in "Update the IP denylist". It has gone quiet, or the IP has been reassigned (common for cloud IPs). |
| Yes | Yes | Some | Keep |
| No | — | — | Keep; check again next quarter |
| — | No | None | Keep; the window isn't complete yet |

### Step 5: Customer check (production database, read-only)

Run query 1 of `doc/ops/waf_rate_limit/requestlog_rate_analysis.sql` (last 90 days). It gives each token customer's peak requests per 5 minutes next to their Django limits. If a customer comes near `waf_api_rate_limit_per_ip`, find its IPs and exempt them before it gets blocked (see "Exempt an IP from the rate rules").

### Step 6: Classify, decide, apply

Look up who owns each IP with `whois <ip>` (for RIPE addresses: `whois -h whois.ripe.net <ip>`).

| Pattern | Action |
|---|---|
| Automation that keeps coming back or stays under the limits: cloud/hosting IP, scripted or headless user agent, many user agents, high % 429s | **Denylist** |
| One-off bursts | Leave to the rate rules |
| Declared crawler that follows robots.txt (e.g. `ShapBot`) | `Crawl-delay` or `Disallow` in `src/react/public/robots.txt` |
| Customer or partner being blocked | **Exemption** (see "Exempt an IP from the rate rules"), or raise the limit |
| Real users being blocked (e.g. logged-in website users, see "Known risk" above) | Revisit the rule conditions in `waf.tf`, or raise `waf_api_anon_rate_limit_per_ip` |

Then:
1. Apply the secret changes and re-run the Production infrastructure deploy.
2. Record in the review ticket:
   - totals per rule,
   - IPs added to or removed from the denylist and why,
   - exemptions,
   - any limit changes.

## Testing a rule

`scripts/waf_rate_limit_test/waf_rate_limit_test.py` sends a chosen number of requests to one URL and separates WAF 429s from Django 429s. Use a non-production environment, ideally Development with a temporarily low limit. Production, Staging and Rba need `--allow-protected-host`; `--yes` only skips the confirmation prompt. On Staging the rules block, so your IP gets 429s for a few minutes after the test.

## Rollback

There is no alarm on `BlockedRequests` yet ([OSDEV-3904](https://opensupplyhub.atlassian.net/browse/OSDEV-3904)), so blocked users show up as support requests. Check `BlockedRequests` per rule daily for the first week after a change (Step 1).

If one customer is blocked, use the emergency un-block above. If real users get blocked more widely:
1. In the WAF console, set the rate rule's action to **Count**. This takes effect immediately.
2. Set `waf_rate_limit_action = "count"` in the environment's tfvars, so the next Terraform apply doesn't switch it back to Block. In Count mode the WAF logs also keep counted requests, so you can see who the rule would have blocked.
