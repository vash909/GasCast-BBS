# GasCast deployment

## Alpine installation

The runtime uses Python 3.11 or newer with asyncio, SQLite, aprslib 0.7.2 and a
native VOACAP executable. The deployed service runs as `gascast`, with up to
16 simultaneous Telnet sessions. During LAN testing on the single-core Sempron
the BBS process used about 20 MiB resident with live feeds and interactive
sessions. Sustained load can increase memory use as the spot buffers fill.

On a fresh Alpine target, run the following from the repository root as root.

```sh
apk add python3 py3-pip libgfortran
addgroup -S gascast
adduser -S -D -H -G gascast gascast
mkdir -p /opt/gascast /var/lib/gascast
chown gascast:gascast /var/lib/gascast
chmod 700 /var/lib/gascast
python3 -m venv --without-pip /opt/gascast-venv
python3 -m pip --python /opt/gascast-venv/bin/python install -r requirements.txt
cp *.py /opt/gascast/
cp -r tests /opt/gascast/
cp deploy/gascast /etc/init.d/gascast
chmod 755 /etc/init.d/gascast
(umask 077 && cp deploy/gascast.conf.example /etc/gascast.conf)
```

Build VOACAP from the upstream source archive distributed by Debian. Its install
step builds and installs the binary coefficient files used by the board.

```sh
apk add --virtual .gascast-voa-build gfortran make gcc musl-dev
cd /tmp
wget https://deb.debian.org/debian/pool/main/v/voacapl/voacapl_0.7.7.orig.tar.gz
echo 'a44d3cbac70074ad50ecea6b7bf6046bf8136b6356f0af1811c9a8f316e01338  voacapl_0.7.7.orig.tar.gz' | sha256sum -c -
tar xzf voacapl_0.7.7.orig.tar.gz
cd jawatson-voacapl-c12a98b
./configure --prefix=/opt/gascast-voacap FFLAGS='-O2 -std=legacy'
make -j1
make install
apk del .gascast-voa-build
```

Set `GASCAST_BIND` to the LAN interface address in `/etc/gascast.conf`.
Set `APRS_FI_API_KEY` there to the key from the operator’s aprs.fi account for station lookup.
Set `APRS_PASSCODE` there and enable `APRS_BEACON=yes` and `APRS_OBJECT=yes`
after confirming the station coordinates. The file is sourced by OpenRC as
root and must be writable and readable only by root. The live configuration
and router credentials belong outside the project. Optional overrides include
`DX_HOST`, `DX_PORT`, `RBN_HOST`, `RBN_PORT`, `CLUSTER_CALL`, `APRS_HOST`,
`APRS_PORT`, `GASCAST_DATA` and `VOACAP_PREFIX`.

```sh
cd /opt/gascast
/opt/gascast-venv/bin/python -m unittest discover -s tests -v
su -s /bin/sh gascast -c '/opt/gascast-venv/bin/python /opt/gascast/bbs.py add-user sysop'
rc-service gascast start
rc-update add gascast default
```

The account, mailbox, article and station database is
`/var/lib/gascast/bbs.sqlite`. For a live backup use SQLite's backup API.
For an offline backup stop the service and copy the entire data directory.

## CP/M and BBC BASIC

Build the emulator once on Alpine, from the project root. The build downloads
and verifies the pinned sources, system image and BASIC archive. It needs a C
compiler only during installation.

```sh
apk add --virtual .gascast-retro-build gcc musl-dev
python3 retro/build.py /opt/gascast-retro
apk del .gascast-retro-build
```

The console uses [superzazu/z80](https://github.com/superzazu/z80), the
[z80pack CP/M 2.2 disk](https://github.com/udo-munk/z80pack) and the generic
[BBC BASIC for Z80](https://www.bbcbasic.co.uk/bbcbasic/z80basic.html)
distribution. Keep the original archive and notices with the installation.
Set `GASCAST_RETRO` to override the runtime directory. A: contains read-only
system tools. B: is a private disk under `$GASCAST_DATA/disks`. Back up these
images while the service is stopped. Each user can open one console, limited
to 30 minutes and 60 CPU seconds. Tilde exits to the Retro menu.

## Public desks

SOTA uses the public [SpottedHam feed](https://www.spottedham.com/ham-radio-spot-feed-api.php)
and POTA reads [active parks](https://api.pota.app/spot/activator).
Both are fetched on demand and cached for 45 seconds. Spot frequencies
are displayed in kHz. Each session has independent band and mode filters.

The BBS directory checks for the monthly [Telnet BBS Guide](https://www.telnetbbsguide.com/lists/download-list/)
at startup, every six hours and when opened. It stores the latest successful
Telnet listing in SQLite. Public Wall posts and One Liners can be removed
by their author or the original sysop account.

Space Weather reads the [NOAA WWV bulletin](https://services.swpc.noaa.gov/text/wwv.txt)
and [planetary Kp observations](https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json).
The chart ends at the newest available observation and marks missing intervals.

Daily CVEs uses the [NVD CVE API 2.0](https://nvd.nist.gov/developers/vulnerabilities)
and the UTC publication day. Rejected records are excluded. The detail screen links
to the source advisory. Ratings prefer CVSS 4.0, then 3.1, 3.0 and 2.0, with
primary assessments preferred within a version. Records awaiting a rating show
`UNRATED`. This service uses data from the NVD API but is not endorsed or
certified by the NVD.

Both feeds use outbound HTTPS without keys. Responses are cached in memory for
ten minutes across sessions. A failed refresh labels the cached result. Public
NVD requests are spaced at least 6.2 seconds apart.

Skeds are stored in the BBS database with UTC start and end times. Any signed-in
operator can post an appointment, withdraw their own, or contact another host by
internal mail. Expired appointments are removed when the board is opened.

## APRS messaging

IU1BOT-4 allows one outgoing user message every 120 seconds across all
accounts and sessions, including replies from Mail. The deadline persists
in SQLite across restarts. A rejected message is never queued. A connection
failure after submission keeps the interval reserved because delivery is
uncertain. Automatic acknowledgements and scheduled beacons run independently.

## APRS station lookup

Station lookup uses the [aprs.fi location API](https://aprs.fi/page/api)
with `APRS_FI_API_KEY`. A callsign without an SSID queries the base call and
SSIDs 1 through 15 together. Results are cached for ten seconds. A single
match opens directly. Multiple matches are sorted by the latest position
or status report.

The card shows the first and last reports at the current coordinates and
the latest status time in UTC. The APRS path comes from aprs.fi. When
GasCast has received a packet locally, the card also shows its receipt
time and lists the local path separately if it differs.

## DX cluster display

The DX desk applies its band and mode filters to the local spot buffer for each
Telnet session. Frequency ranges in `dxspots.py` use the international
[ADIF band enumeration](https://adif.org/315/ADIF_315.htm#Band_Enumeration).
Mode aliases come from the free-text report. A missing or ambiguous label is
shown as `Unknown`. Add band ranges or report aliases in that module to extend
both the classifier and the filter menus.

Home sections and shortcut labels are grouped in `terminal.HOME_SECTIONS`.
Screens share the width-aware panel and table renderers in `terminal.py`.
Home commands are handled after login in `Board.client`.

## Bulletin access

At the home prompt, type `/sysop` to open the unlisted bulletin desk.
The original `sysop` account can grant publishing access to a registered
nickname with `G`. Those operators can open the same desk and use `W` to
write a bulletin. Choose an existing category or create one, finish the
body with a line containing only a dot, then confirm publication.

## 44net forwarding

Test the BBS from the LAN before changing the router. Record the current Telnet
forward and its destination for rollback. Forward the public tunnel port to the
BBS host on TCP 2323 and verify the banner from outside the LAN.

The example in `deploy/40-gascast-return.nft` illustrates the return-path
rule for an OpenWrt installation using mark 0x45. Adapt the example LAN address,
interface, tunnel endpoint and mark to the router's own policy routing before
installing it. To roll back, restore the previous forward, remove the new
return-path rule, reload the firewall and verify the previous banner.
