-- Count the total number of contributors which cumulate each month
-- Count cumulative level of contributor type by % only for contributors that have active data.
-- Open Supply Hub staff accounts are excluded, except Union contributors:
-- a Union administered from an opensupplyhub.org account is still counted,
-- because OS Hub may share data on behalf of Unions that it is in an active
-- partnership with and that have agreed to that support.
-- This also adds that contributor to total_contributors, so the other types'
-- percentages here are slightly lower than in contributor_type_by_percent.
WITH base_query AS (
  SELECT
    min(to_char(s.created_at, 'YYYY-MM')) AS month,
    c.id,
    c.contrib_type
  FROM api_facilitymatch m
    JOIN api_facility f ON m.facility_id = f.id AND f.is_candidate = false
    JOIN api_facilitylistitem i ON m.facility_list_item_id = i.id
    JOIN api_source s ON i.source_id = s.id
    JOIN api_contributor c ON s.contributor_id = c.id
    JOIN api_user u ON u.id = c.admin_id
  WHERE m.status NOT IN ('REJECTED', 'PENDING')
    AND u.email NOT LIKE '%openapparel.org%'
    AND (
      u.email NOT LIKE '%opensupplyhub.org%'
      OR (u.email LIKE '%opensupplyhub.org%' AND c.contrib_type = 'Union')
    )
  GROUP BY c.id, c.contrib_type
),
monthly_counts AS (
  SELECT
    month,
    COUNT(*) AS total_contributors,
    COUNT(*) FILTER (WHERE contrib_type = 'Brand / Retailer') AS "Brand / Retailer",
    COUNT(*) FILTER (WHERE contrib_type = 'Civil Society Organization') AS "Civil Society Organization",
    COUNT(*) FILTER (WHERE contrib_type = 'Facility / Factory / Manufacturing Group / Supplier / Vendor') AS "Facility / Factory / Manufacturing Group / Supplier / Vendor",
    COUNT(*) FILTER (WHERE contrib_type = 'Multi-Stakeholder Initiative') AS "Multi-Stakeholder Initiative",
    COUNT(*) FILTER (WHERE contrib_type = 'Auditor / Certification Scheme / Service Provider') AS "Auditor / Certification Scheme / Service Provider",
    COUNT(*) FILTER (WHERE contrib_type = 'Academic / Researcher / Journalist / Student') AS "Academic / Researcher / Journalist / Student",
    COUNT(*) FILTER (WHERE contrib_type = 'Union') AS "Union",
    COUNT(*) FILTER (WHERE contrib_type = 'Other') AS "Other"
  FROM base_query
  GROUP BY month
),
cumulative_counts AS (
  SELECT
    month,
    SUM(total_contributors) OVER (ORDER BY month) AS total_contributors,
    SUM("Brand / Retailer") OVER (ORDER BY month) AS "Brand / Retailer",
    SUM("Civil Society Organization") OVER (ORDER BY month) AS "Civil Society Organization",
    SUM("Facility / Factory / Manufacturing Group / Supplier / Vendor") OVER (ORDER BY month) AS "Facility / Factory / Manufacturing Group / Supplier / Vendor",
    SUM("Multi-Stakeholder Initiative") OVER (ORDER BY month) AS "Multi-Stakeholder Initiative",
    SUM("Auditor / Certification Scheme / Service Provider") OVER (ORDER BY month) AS "Auditor / Certification Scheme / Service Provider",
    SUM("Academic / Researcher / Journalist / Student") OVER (ORDER BY month) AS "Academic / Researcher / Journalist / Student",
    SUM("Union") OVER (ORDER BY month) AS "Union",
    SUM("Other") OVER (ORDER BY month) AS "Other"
  FROM monthly_counts
)
SELECT
  month,
  total_contributors,
  add_percent_to_number(total_contributors, "Brand / Retailer") AS "Brand / Retailer",
  add_percent_to_number(total_contributors, "Civil Society Organization") AS "Civil Society Organization",
  add_percent_to_number(total_contributors, "Facility / Factory / Manufacturing Group / Supplier / Vendor") AS "Facility / Factory / Manufacturing Group / Supplier / Vendor",
  add_percent_to_number(total_contributors, "Multi-Stakeholder Initiative") AS "Multi-Stakeholder Initiative",
  add_percent_to_number(total_contributors, "Auditor / Certification Scheme / Service Provider") AS "Auditor / Certification Scheme / Service Provider",
  add_percent_to_number(total_contributors, "Academic / Researcher / Journalist / Student") AS "Academic / Researcher / Journalist / Student",
  add_percent_to_number(total_contributors, "Union") AS "Union",
  add_percent_to_number(total_contributors, "Other") AS "Other"
FROM cumulative_counts
ORDER BY month DESC;