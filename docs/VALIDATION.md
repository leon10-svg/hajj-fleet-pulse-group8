# Validation status
## Performed in this workspace
- Read the ten-page course handout and used the existing corrected project package with its simulator, 57 plan rows and 2,090 bus CSV rows.
- Python compilation of ingester, tools, simulator modules and tests.
- Three existing fault-matching unit cases passed: repeated key, altered bus ID and altered GPS coordinates.
- Generated and rendered the six-page implementation report and the updated ER diagram.
- Docker command was detected, but the work environment could not access the Docker socket and localhost simulator was not accessible. No database or end-to-end SQL execution was possible here.

## Required on the team machine
1. Run local smoke test; confirm schema DDL, CSV and API reference mappings, WebSocket capture and clean shutdown.
2. Verify raw = audited rows and raw = accepted + rejected. Check device timestamp uniqueness and nonempty MobilityDB trajectories and zone visits.
3. Coordinate a full instructor shared run and compare actual/reported counts and status snapshots. Retain capture log.
4. Run fault matching against the truth log **of that exact run**, check missed/multi-fault events and review unmatched rejections. The DQ thresholds are heuristics, not guaranteed perfect detection.
5. Read all five measured EXPLAIN plans per phase, check actual scan types and index effects, and review the slowest-plan dwell table.
6. Regenerate the final report and verify all six pages are readable. Complete team identifiers if required.

Limitations: no automatic source replay on network disconnects; COPY commit acknowledgement failures can lead to raw duplicates; first-point GPS corruption and long gaps complicate jump detection; report speed uses rounded per-bus values as in the handout; clocks and baseline counters must be verified. The 30-wall-second trajectory gap threshold assumes default reporting cadence. The local smoke test is not graded evidence.

## Subsequent execution on the team Mac

All DDL, stream ingestion, transformations, MobilityDB trajectories, zone
events, analytics, benchmarks and report generation completed. The original
client counted 153,685 records; a second simultaneous capture contaminated the
raw database. A separate restored clone was recovered, leaving one record
unaccounted for. The original client audit is retained separately; the
submitted audit was reconstructed.

- Recovered raw and reconstructed audit: 153,684 each.
- Silver 149,103 plus rejected 4,581 equals recovered raw.
- 2,039 trajectories; 15,935 zone visits; 57 plans.
- 4,201/4,301 supported injected events matched the expected primary rule.
  4,553/4,581 rejected rows matched the same rule; 27 unmatched rejected
  rows require manual review and are not proven false positives.
- Median (5 measurements each): A 12.202 to 0.039 ms; B 1012.642 to
  7.857 ms; C 32.293 to 33.736 ms. Complete JSON plans and actual CSVs are included.
- The submitted ZIP was integrity-checked and the report generated from the
  actual recovered exports. The shared simulator was unavailable according to
  the team; no shared result is claimed. Team identifiers still need adding
  if required. See docs/RECOVERY.md.
