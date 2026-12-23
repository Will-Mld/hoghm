#!/usr/bin/env bash
# Once, in the folder 'project' of the workspace, on a Linux machine with systemd: bash ship/setup.sh JAVA17-FOLDER MVN [IGNITE].
# Makes this folder a checkout of Apache Ignite 2.17.0 with the ticket sale in it and builds Ignite's core. A private "remote", a "UAT" and Maven's files go into
# the folder 'lab' beside it. IGNITE: a clone of Ignite that is there already; without it Ignite is fetched from GitHub. Afterwards nothing can reach that repository.
set -euo pipefail
HERE=$(cd "$(dirname "$0")/.." && pwd); D=$(realpath -m "$HERE/../lab"); export JAVA_HOME=$(realpath "$1"); MVN=$(realpath "$2"); FROM=${3:-https://github.com/apache/ignite.git}
mkdir -p "$D"; cd "$HERE"
[ -d .git ] || { git init -q; git fetch -q --depth 1 "$FROM" refs/tags/2.17.0:refs/tags/2.17.0; git checkout -q 2.17.0; }  # the ticket sale and ship are new files there: they stay
[ "$(git rev-parse '2.17.0^{commit}')" = d53d4540b64bb4a25f1a5a1003c4338727628c9f ] || { echo "this is not Ignite 2.17.0"; exit 1; }
[ -f "$D/m2/org/apache/ignite/ignite-core/2.17.0/ignite-core-2.17.0.jar" ] || "$MVN" -B -ntp -Dmaven.repo.local="$D/m2" -Dmaven.javadoc.skip=true -pl modules/core -am -Dmaven.test.skip=true install | tail -5
git remote remove origin 2>/dev/null || true
git checkout -q -B ticket-sale
grep -q modules/ticket-sale pom.xml || sed -i 's#^\( *\)<module>modules/core</module>#&\n\1<module>modules/ticket-sale</module>#' pom.xml
grep -qx .ship/ .git/info/exclude || printf '%s\n' .hoghm/ .ship/ .idea/ __pycache__/ '*.iml' >> .git/info/exclude
mkdir -p .ship "$D/uat"
printf '{"java": "%s", "mvn": "%s", "m2": "%s", "uat": "%s"}\n' "$JAVA_HOME" "$MVN" "$D/m2" "$D/uat" > .ship/place.json
"$MVN" -B -ntp -Dmaven.repo.local="$D/m2" -Dmaven.javadoc.skip=true -pl modules/ticket-sale package surefire:test -DskipTests | tail -4  # loads what the later builds without the network need
[ -d "$D/private.git" ] || { git init -q --bare "$D/private.git"; git -C "$D/private.git" config receive.shallowUpdate true; }
git remote add private "$D/private.git" 2>/dev/null || true
git add -A modules/ticket-sale ship pom.xml; git -c user.name=lab -c user.email=lab@local commit -qm "Ticket sale: first version" || true
git push -q private ticket-sale
python3 -B ship/ship.py first
