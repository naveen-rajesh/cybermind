# Vulnerability Advisory Summary: ShareVault File Transfer

*Fictional sample advisory for testing Cybermind. The product and vulnerability are invented.*

## Overview

ShareVault Managed File Transfer versions 7.0 through 7.4.2 contain a SQL injection flaw in the guest upload endpoint, tracked as CVE-2026-11873 with a CVSS score of 9.8. An unauthenticated attacker can run arbitrary SQL, create an administrator account and download every stored file.

## Affected and fixed versions

Versions 7.0 to 7.4.2 are affected. Version 7.4.3, released on 9 January 2026, fixes the flaw. Version 6.x is not affected because it has no guest upload feature.

## Exploitation in the wild

Mass exploitation began on 12 January 2026, three days after the fix was released. Attackers dropped a web shell named human2.aspx and exfiltrated files in bulk. Exploitation traffic came mostly from 198.51.100.140 and 198.51.100.141.

## Mitigation

Upgrade to 7.4.3. If you cannot upgrade immediately, disable the guest upload feature and block external access to the /guest/upload path at the web application firewall. Search the web root for human2.aspx and for administrator accounts created after 12 January 2026; their presence means the server was compromised and should be rebuilt, not just patched.
