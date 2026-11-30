# Security policy

## Supported versions

Security fixes are made on the `main` branch and included in the next release. Please use the
latest version - the Raspberry Pi and the GUI must always run the same version.

## Reporting a vulnerability

Please **do not open a public issue** for a security vulnerability. Report it privately via
**[Security → Report a vulnerability](https://github.com/michaelmunz/mosp_controller/security/advisories/new)**
(GitHub private vulnerability reporting).

Please include:

- what is affected (controller on the Raspberry Pi, GUI, CLI, a node, the installation) and the
  software version (`git log -1 --format=%h`)
- how the problem can be reproduced
- what an attacker could achieve

You will get an answer within two weeks. Fixed vulnerabilities are published as GitHub security
advisory after the fix is released.

## Safety problems

Problems that can make a platform move unexpectedly or prevent it from stopping (emergency stop,
heartbeat, obstacle avoidance) are **safety** problems. If they cannot be exploited by someone else,
report them as normal issue with the label `safety` - they are handled with priority. If in doubt,
report privately as described above.

## Known limitations (by design)

- The MQTT broker on the Raspberry Pi accepts connections without authentication
  (`allow_anonymous true`). Everybody in the network can read all data and control the platform.
  The platforms are meant for the laboratory network, not for open networks.
- MQTT messages are not encrypted.

These are not vulnerabilities in the sense of this policy, but please report ideas to improve them
as feature request.
