#!/usr/bin/env bash
# Tests the built Hoghm plugin in an isolated, headless IntelliJ IDEA: no window, no clipboard, own config, plugins and home folder.
# HoghmSelfTest.java is added only to the copy in the test folder.
# Usage: ./run.sh [plugin ZIP] [--keep]      FLOW=folder of the Hoghm that the plugin calls, on a Windows drive (default: the copy that this script is in)
set -euo pipefail
# HOGHM_PYW = folder of a Windows Python. HOGHM_WRAP = a program that starts the Windows programs with limits; without it they start as they are.
cd "$(dirname "$0")"
IDEW=${HOGHM_IDE:?the Windows folder of an IDEA 2026.2 or newer}; IDE=$(wslpath -u "$IDEW")
WJ=${HOGHM_WRAP:-env}; PYW=${HOGHM_PYW:?the folder of a Windows Python}
ZIP=${1:-$(ls -t ../idea-plugin/dist/*.zip | head -1)}; KEEP=${2:-}; STAMP=$(date +%Y%m%d-%H%M%S)
WTEMP=$(cd /mnt/c && cmd.exe /c 'echo %TEMP%' | tr -d '\r'); ENVW="$WTEMP\\hoghm-ide-$STAMP"; ENV=$(wslpath -u "$ENVW")
UHOME=$(wslpath -u "$(cd /mnt/c && cmd.exe /c 'echo %USERPROFILE%' | tr -d '\r')")
PRODUCT=$(grep -o '"dataDirectoryName": "[^"]*' "$IDE/product-info.json" | sed 's/.*"//' | head -1)
EVID=$PWD/evidence/$STAMP; mkdir -p "$ENV"/{config,system,plugins,log,home,projects,tmp,results,roaming,local,classes} "$EVID"
echo "plugin: $ZIP"; echo "test folder: $ENVW"
WATCH="$UHOME/AppData/Roaming/JetBrains/$PRODUCT"
snapshot() { find "$WATCH" -maxdepth 2 -printf '%P|%s|%T@\n' 2>/dev/null | sort; }
snapshot > "$ENV/before.txt"
python3 -I -c "import sys,zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" "$ZIP" "$ENV/plugins"
"$WJ" "$IDEW\\jbr\\bin\\javac.exe" -J-Xmx512m --release 21 -encoding UTF-8 -nowarn -cp "$IDEW\\lib\\*;$ENVW\\plugins\\hoghm-idea\\lib\\*" -d "$ENVW\\classes" "$(wslpath -w HoghmSelfTest.java)"
python3 - "$ENV" <<'EOF'
import sys, zipfile, pathlib, re, shutil
env=pathlib.Path(sys.argv[1]); lib=env/"plugins/hoghm-idea/lib"
with zipfile.ZipFile(lib/"hoghm-selftest.jar","w") as z:
    for f in sorted((env/"classes").rglob("*.class")): z.write(f,f.relative_to(env/"classes").as_posix())
jar=lib/"hoghm-idea.jar"; tmp=lib/"x.tmp"
spy='    <listener class="dev.hoghm.idea.HoghmSelfTest$NoticeSpy" topic="com.intellij.notification.Notifications"/>\n'
with zipfile.ZipFile(jar) as i, zipfile.ZipFile(tmp,"w",zipfile.ZIP_DEFLATED) as o:
    for it in i.infolist():
        d=i.read(it.filename)
        if it.filename=="META-INF/plugin.xml":
            x,n=re.subn(r'(<extensions defaultExtensionNs="com\.intellij">)',r'\1\n    <appStarter id="hoghmSelfTest" implementation="dev.hoghm.idea.HoghmSelfTest"/>',d.decode("utf-8"),count=1); assert n==1
            x,n=re.subn(r'</idea-plugin>','  <applicationListeners>\n'+spy+'  </applicationListeners>\n  <projectListeners>\n'+spy+'  </projectListeners>\n</idea-plugin>',x); assert n==1
            d=x.encode("utf-8")
        o.writestr(it,d)
shutil.move(tmp,jar)
EOF
F=${ENVW//\\//}
# FLOW=bundled (the default when the ZIP brings Hoghm along): the settings stay blank, so the plugin uses what came in the ZIP
[ -d "$ENV/plugins/hoghm-idea/app" ] && FLOW=${FLOW:-bundled}
[ "${FLOW:-}" = bundled ] && FLOWW=bundled || FLOWW=$(wslpath -w "${FLOW:-$(cd ../app && pwd)}"); case $FLOWW in \\\\*) echo "FAIL the Hoghm folder must be on a Windows drive: $FLOWW"; exit 1;; esac
"$WJ" "$PYW\\python.exe" -X utf8 -B "$(wslpath -w make_plan.py)" "$ENVW\\projects\\plan" "$ENVW\\projects\\my game Հայ"
STAGE=$(wslpath -w "$(cd .. && pwd)"); PATHW=$PYW; if [ "$FLOWW" = bundled ]; then PATHW=""; fi  # without any Python in the PATH
mkdir -p "$ENV/config/options"; [ "$FLOWW" = bundled ] || printf '<application>\n  <component name="HoghmSettings">\n    <option name="folder" value="%s" />\n  </component>\n</application>\n' "$FLOWW" > "$ENV/config/options/hoghm.xml"
printf 'idea.config.path=%s/config\nidea.system.path=%s/system\nidea.plugins.path=%s/plugins\nidea.log.path=%s/log\n' "$F" "$F" "$F" "$F" > "$ENV/idea.properties"
printf '%s\n' org.jetbrains.completion.full.line com.intellij.searcheverywhere.ml org.intellij.qodana org.jetbrains.kotlin com.intellij.spring com.intellij.spring.boot com.intellij.spring.boot.initializr com.intellij.javaee com.intellij.javaee.el org.jetbrains.plugins.github org.jetbrains.plugins.gitlab com.intellij.mcpServer > "$ENV/config/disabled_plugins.txt"
# all together stays under 2 GB: with more for the IDEA, a limit of 2 GB leaves no memory for Hoghm's own programs
printf '%s\n' -Xmx600m -XX:+UseSerialGC -XX:TieredStopAtLevel=1 -XX:ReservedCodeCacheSize=120m "-Dhoghm.test.patience=${HOGHM_PATIENCE:-1}" -Djava.awt.headless=true "-Duser.home=$ENVW\\home" "-Dhoghm.test.flow=$FLOWW" "-Dhoghm.test.stage=$STAGE" "-Dhoghm.test.python=$PYW\\python.exe" -Dhoghm.welcome=off -Didea.trust.all.projects=true -Djb.consents.confirmation.enabled=false -Didea.initially.ask.config=never > "$ENV/idea.vmoptions"
printf '%s\r\n' '@echo off' 'setlocal' 'set "E=%~dp0"' 'set "IDEA_PROPERTIES=%E%idea.properties"' 'set "IDEA_VM_OPTIONS=%E%idea.vmoptions"' 'set "USERPROFILE=%E%home"' 'set "HOME=%E%home"' 'set "APPDATA=%E%roaming"' 'set "LOCALAPPDATA=%E%local"' 'set "TMP=%E%tmp"' 'set "TEMP=%E%tmp"' "set \"PATH=$PATHW;%SystemRoot%\\System32\"" "call \"$IDEW\\bin\\idea.bat\" hoghmSelfTest \"%E%results\"" > "$ENV/run.cmd"
[ -z "${HOGHM_DEMOS:-}" ] || { cp -r ../demo-projects "$ENV/projects/demos"; echo "-Dhoghm.test.demos=$ENVW\\projects\\demos" >> "$ENV/idea.vmoptions"; }  # the two demo projects in place of all other checks
timeout $((1800 * ${HOGHM_PATIENCE:-1})) "$WJ" cmd.exe /c "$ENVW\\run.cmd" > "$ENV/results/console.txt" 2>&1 || true
# only this test's own processes: their command line names the test folder
"$WJ" powershell.exe -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { \$_.CommandLine -like '*hoghm-ide-$STAMP*' -and \$_.CommandLine -notlike '*Get-CimInstance*' } | ForEach-Object { 'LEFTOVER ' + \$_.Name + ' ' + \$_.ProcessId; Stop-Process -Id \$_.ProcessId -Force -ErrorAction SilentlyContinue }" | tr -d '\r' | tee "$ENV/results/leftovers.txt"
snapshot > "$ENV/after.txt"; diff -q "$ENV/before.txt" "$ENV/after.txt" >/dev/null && echo "PASS the user's IDEA settings are unchanged" || echo "NOTE the user's IDEA settings folder changed (the user's IDEA may be open)"
cp "$ENV"/results/* "$EVID"/; cp "$ENV/log/idea.log" "$EVID/" 2>/dev/null || true
grep -E "^(PASS|FAIL|INFO)|passed," "$EVID/result.txt" 2>/dev/null | cut -c1-300 || { echo "FAIL no results"; tail -20 "$EVID/console.txt"; }
if grep -q " 0 failed" "$EVID/result.txt" 2>/dev/null && [ "$KEEP" != "--keep" ]; then rm -rf "$ENV"; else echo "kept: $ENVW"; fi
