-- Split out from mysql_mode.sql by "capability-confirmation tier / minimum version."
-- Reason for the split: if the runner ran the same positive-example script against every target version,
--   a lower version lacking the capability would misreport "version not supported" as the entire positive-example suite failing.
-- Basis: references/capability-matrix.md, SKILL.md section 2 "Capability Confirmation Tiers"

-- Applies to: target version >= V4.3.5 (auto-partition splitting SIZE, minimum version confirmed, C1)

USE obtd_it;

-- 18) Auto-partitioning (>= V4.3.5): first-level RANGE + has a primary key + partition key is a prefix of the primary key
CREATE TABLE t_autosplit (
  id      BIGINT NOT NULL,
  payload VARCHAR(128),
  PRIMARY KEY (id)
) PARTITION BY RANGE(id) SIZE('2G');

-- 18b) Observation for partitioning.md §3.2: an explicit SIZE clause needs no tenant switch. The official
--      enable_auto_split page says the switch "does not take effect" when the clause is written. Record the
--      switch as found (default false) and the table as created: on an instance where enable_auto_split is
--      false, SHOW CREATE TABLE must still carry the auto-partition SIZE property. Backfill the result into
--      partitioning.md §3.2 (it is currently confirmed from the V4.3.5 docs only).
SHOW PARAMETERS LIKE 'enable_auto_split';
SHOW CREATE TABLE t_autosplit;

