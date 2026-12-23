#!/usr/bin/env bash
# The same test as run.sh, on Linux (for example the cloud machine): an isolated IntelliJ IDEA without a window, own config, plugins and home folder. No model.
# The plugin wants Windows folders. Only in the test copy this one check is taken out of HoghmService; everything else is the plugin ZIP as it is.
# Usage: HOGHM_IDE=folder of IDEA ./run-linux.sh [plugin ZIP] [--keep]
# With HOGHM_PROJECT and HOGHM_PLAN it opens this real project instead, starts the plan in the panel and takes a picture of every change. The plan's agents and
# commands are real then. HOGHM_WORDS is the answer to the plan's questions (left out: it stops there); HOGHM_MINUTES the longest time (60).
# HOGHM_RUN (a run's folder) in place of HOGHM_PLAN: continue this run. HOGHM_FLOW: the folder of the Hoghm that the panel works with (else the one beside this file).
set -euo pipefail
cd "$(dirname "$0")"; HERE=$PWD; TOP=$(cd .. && pwd); FLOW=$TOP/app; IDE=${HOGHM_IDE:?folder of an installed IDEA}; PY=$(command -v python3)
ZIP=$(realpath "${1:-$(ls -t ../idea-plugin/dist/*.zip | head -1)}"); KEEP=${2:-}; STAMP=$(date +%Y%m%d-%H%M%S)
ENV=${HOGHM_TEST_TMP:-$HOME/.cache}/hoghm-ide-$STAMP; EVID=$HERE/evidence/$STAMP; SHOP="$ENV/projects/my game Հայ"
mkdir -p "$ENV"/{config/options,system,plugins,log,home,projects,tmp,results,classes,src} "$EVID"
echo "plugin: $ZIP"; echo "test folder: $ENV"
"$PY" -I -c "import sys,zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" "$ZIP" "$ENV/plugins"
grep -q ' && !projectPath.startsWith("/" )' ../idea-plugin/src/main/java/dev/hoghm/idea/HoghmService.java || { echo "FAIL the check for Windows folders looks different now"; exit 1; }
sed 's# && !projectPath.startsWith("/" )##' ../idea-plugin/src/main/java/dev/hoghm/idea/HoghmService.java > "$ENV/src/HoghmService.java"
"$IDE/jbr/bin/javac" -J-Xmx512m --release 21 -encoding UTF-8 -nowarn -cp "$IDE/lib/*:$IDE/lib/modules/*:$ENV/plugins/hoghm-idea/lib/*" -d "$ENV/classes" "$ENV/src/HoghmService.java" HoghmSelfTest.java
"$PY" - "$ENV" <<'PYTHON'
import pathlib, re, shutil, sys, zipfile
env = pathlib.Path(sys.argv[1]); jar = env / "plugins/hoghm-idea/lib/hoghm-idea.jar"; tmp = jar.with_name("x.tmp")
spy = '    <listener class="dev.hoghm.idea.HoghmSelfTest$NoticeSpy" topic="com.intellij.notification.Notifications"/>\n'
new = {f.relative_to(env / "classes").as_posix(): f.read_bytes() for f in (env / "classes").rglob("*.class")}
with zipfile.ZipFile(jar) as i, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as o:
    for it in i.infolist():
        if it.filename in new:
            continue
        d = i.read(it.filename)
        if it.filename == "META-INF/plugin.xml":
            x, n = re.subn(r'(<extensions defaultExtensionNs="com\.intellij">)', r'\1\n    <appStarter id="hoghmSelfTest" implementation="dev.hoghm.idea.HoghmSelfTest"/>', d.decode("utf-8"), count=1); assert n == 1
            x, n = re.subn(r'</idea-plugin>', '  <applicationListeners>\n' + spy + '  </applicationListeners>\n  <projectListeners>\n' + spy + '  </projectListeners>\n</idea-plugin>', x); assert n == 1
            x, n = re.subn(r'  <depends>com\.intellij\.modules\.os\.windows</depends>\n', '', x); assert n == 1  # the panel is for Windows; here it is only tried
            d = x.encode("utf-8")
        o.writestr(it, d)
    for name, d in new.items():
        o.writestr(name, d)
shutil.move(tmp, jar)
PYTHON
[ -n "${HOGHM_PROJECT:-}" ] && SHOP=$HOGHM_PROJECT || "$PY" -B make_plan.py "$ENV/projects/plan" "$SHOP"
STAGE=$TOP; FLOW=${HOGHM_FLOW:-$FLOW}
if [ -z "${HOGHM_PROJECT:-}" ] && [ -d "$ENV/plugins/hoghm-idea/app" ]; then  # the Hoghm of the ZIP, in a home, as on a real PC; only its small Python is for Windows
  HOME="$ENV/home" "$PY" -B "$ENV/plugins/hoghm-idea/app/hoghm.py" home install > "$ENV/results/home-install.txt" 2>&1 || { echo "FAIL the home can't be made"; cat "$ENV/results/home-install.txt"; exit 1; }
  FLOW=$(ls -d "$ENV"/home/.hoghm/app/app-*); echo "INFO Hoghm from the ZIP: $(basename "$FLOW")"
fi
printf 'idea.config.path=%s/config\nidea.system.path=%s/system\nidea.plugins.path=%s/plugins\nidea.log.path=%s/log\n' "$ENV" "$ENV" "$ENV" "$ENV" > "$ENV/idea.properties"
printf '#!/bin/sh\nunset LD_LIBRARY_PATH FONTCONFIG_FILE\nexec "%s" "$@"\n' "$PY" > "$ENV/python3"; chmod +x "$ENV/python3"; PY=$ENV/python3  # IDEA's fonts need a library folder that other programs must not see
printf '<application>\n  <component name="HoghmSettings">\n    <option name="folder" value="%s" />\n    <option name="python" value="%s" />\n  </component>\n</application>\n' "$FLOW" "$PY" > "$ENV/config/options/hoghm.xml"
printf '%s\n' org.jetbrains.completion.full.line com.intellij.searcheverywhere.ml org.intellij.qodana org.jetbrains.kotlin com.intellij.spring com.intellij.spring.boot com.intellij.spring.boot.initializr com.intellij.javaee com.intellij.javaee.el org.jetbrains.plugins.github org.jetbrains.plugins.gitlab com.intellij.mcpServer > "$ENV/config/disabled_plugins.txt"
printf '%s\n' -Xmx1500m -Djava.awt.headless=true "-Duser.home=$ENV/home" "-Djava.io.tmpdir=$ENV/tmp" -Dhoghm.welcome=off -Didea.trust.all.projects=true -Djb.consents.confirmation.enabled=false -Didea.initially.ask.config=never "-Dhoghm.test.python=$PY" "-Dhoghm.test.flow=$FLOW" "-Dhoghm.test.stage=$STAGE" > "$ENV/idea.vmoptions"
H=$ENV/home; LIMIT=1800; X=(XDG_CONFIG_HOME="$H/.config" XDG_CACHE_HOME="$H/.cache" XDG_DATA_HOME="$H/.local/share")
if [ -n "${HOGHM_PROJECT:-}" ]; then  # real agents need the real home folder for their sign-in; IDEA itself still gets the test folder (user.home)
  printf '%s\n' "-Dhoghm.test.project=$HOGHM_PROJECT" "-Dhoghm.test.plan=${HOGHM_PLAN:-}" "-Dhoghm.test.run=${HOGHM_RUN:-}" "-Dhoghm.test.words=${HOGHM_WORDS:-}" "-Dhoghm.test.minutes=${HOGHM_MINUTES:-60}" >> "$ENV/idea.vmoptions"
  sed -i 's/-Xmx1500m/-Xmx3g/' "$ENV/idea.vmoptions"; echo org.jetbrains.idea.maven >> "$ENV/config/disabled_plugins.txt"; H=$HOME; LIMIT=$((${HOGHM_MINUTES:-60} * 60 + 600)); X=()
fi
own=$IDE/plugins/remote-dev-server/selfcontained; FONTS=()
if [ -d "$own" ]; then  # a server has no fonts: IDEA brings some for this
  printf '<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd"><fontconfig><dir>%s</dir><dir>%s</dir><cachedir>%s</cachedir><match target="pattern"><test name="family"><string>sans-serif</string></test><edit name="family" mode="prepend" binding="strong"><string>Inter</string></edit></match><match target="pattern"><test name="family"><string>sans</string></test><edit name="family" mode="prepend" binding="strong"><string>Inter</string></edit></match></fontconfig>' "$IDE/jbr/lib/fonts" "$own" "$ENV/tmp" > "$ENV/fonts.conf"
  FONTS=(FONTCONFIG_FILE="$ENV/fonts.conf" LD_LIBRARY_PATH="$own/lib")
fi
env -i PATH="$PATH" LANG=C.UTF-8 HOME="$H" TMPDIR="$ENV/tmp" "${X[@]}" "${FONTS[@]}" \
  IDEA_PROPERTIES="$ENV/idea.properties" IDEA_VM_OPTIONS="$ENV/idea.vmoptions" timeout $LIMIT "$IDE/bin/idea.sh" hoghmSelfTest "$ENV/results" > "$ENV/results/console.txt" 2>&1 || true
HOME="$H" "$PY" -X utf8 -B "$FLOW/hoghm.py" helpers stop --project "$SHOP" > "$ENV/results/helpers-stop.txt" 2>&1 || true
sleep 2  # only this test's own programs: their command line names the test folder
mine=$(pgrep -f "hoghm-ide-$STAMP" || true)
for p in $mine; do [ -r /proc/$p/cmdline ] && echo "LEFTOVER $p $(tr '\0' ' ' < /proc/$p/cmdline | cut -c1-160)" && kill "$p" 2>/dev/null; done > "$ENV/results/leftovers.txt" 2>/dev/null || true
cat "$ENV/results/leftovers.txt"
cp -r "$ENV"/results/* "$EVID"/; cp "$ENV/log/idea.log" "$EVID/" 2>/dev/null || true
grep -E "^(PASS|FAIL|INFO)|passed," "$EVID/result.txt" 2>/dev/null | cut -c1-400 || { echo "FAIL no results"; tail -20 "$EVID/console.txt"; }
[ "$KEEP" = "--keep" ] && echo "kept: $ENV" || true
