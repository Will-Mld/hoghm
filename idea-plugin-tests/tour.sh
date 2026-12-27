#!/usr/bin/env bash
# The tour: a throwaway IntelliJ IDEA WITH a window (own config, plugins, user home, Hoghm home and project), the built plugin with -Dhoghm.outside=on,
# Hoghm played by played.py, Air played by fake_air.py, IDEA's own MCP server as a second witness. tour.py presses every part of the panel once.
# Usage: ./tour.sh [plugin ZIP] [--keep]     from a copy on a Windows drive. HOGHM_IDE, HOGHM_PYW, HOGHM_WRAP as for run.sh. MCP=off: without the MCP server.
# ONLY=first_start,library: only these parts of tour.py.
# At the end it stops only its own processes (their command line names this tour's folder) and checks that the user's IDEA settings didn't change.
set -uo pipefail
cd "$(dirname "$0")"; ONLY=${ONLY:-}
export HOGHM_PATIENCE=${HOGHM_PATIENCE:-1} WSLENV=${WSLENV:+$WSLENV:}HOGHM_PATIENCE
IDEW=${HOGHM_IDE:?the Windows folder of an IDEA 2026.2 or newer}; IDE=$(wslpath -u "$IDEW")
WJ=${HOGHM_WRAP:-env}; PYW=${HOGHM_PYW:?the folder of a Windows Python}
ZIP=${1:-$(ls -t ../idea-plugin/dist/*.zip | head -1)}; KEEP=${2:-}; STAMP=$(date +%Y%m%d-%H%M%S); MCP=${MCP:-on}; MCPPORT=${MCPPORT:-64361}
FLOWW=$(wslpath -w "$(cd .. && pwd)"); case $FLOWW in \\\\*) echo "FAIL the tour must run from a copy on a Windows drive: $FLOWW"; exit 1;; esac
WTEMP=$(cd /mnt/c && cmd.exe /c 'echo %TEMP%' | tr -d '\r'); ENVW="$WTEMP\\hoghm-win-$STAMP"; ENV=$(wslpath -u "$ENVW"); F=${ENVW//\\//}
UHOME=$(wslpath -u "$(cd /mnt/c && cmd.exe /c 'echo %USERPROFILE%' | tr -d '\r')")
PRODUCT=$(grep -o '"dataDirectoryName": "[^"]*' "$IDE/product-info.json" | sed 's/.*"//' | head -1)
EVID=$PWD/evidence/tour-$STAMP; EVIDW=$(wslpath -w "$PWD")\\evidence\\tour-$STAMP
mkdir -p "$ENV"/{config/options,system,plugins,log,home,proj/game,proj/plan,tmp,roaming,local,stand-in/runs,air} "$EVID"
echo "plugin: $ZIP"; echo "tour folder: $ENVW"; echo "evidence: $EVID"
WATCH="$UHOME/AppData/Roaming/JetBrains/$PRODUCT"
snapshot() { find "$WATCH" -maxdepth 2 -printf '%P|%s|%T@\n' 2>/dev/null | sort; }
snapshot > "$ENV/before.txt"
python3 -I -c "import sys,zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" "$ZIP" "$ENV/plugins"
# the stand-in for Hoghm, the project with its played Hoghm agent, the plans of the tests
cp played.py "$ENV/stand-in/hoghm.py"; cp ../idea-plugin/samples/main.json "$ENV/stand-in/main.json"
python3 -c "import json,sys; print(json.dumps({'hoghm': sys.argv[1] + '\\\\app\\\\hoghm.py'}))" "$FLOWW" > "$ENV/stand-in/real.json"
cp -r ../app/demo/puzzle/project/. "$ENV/proj/game/"; mkdir -p "$ENV/proj/game/.hoghm/library/agents"
echo '{"about": "Played for the tour", "onCall": true, "agent": {"agent": "fake-keep"}}' > "$ENV/proj/game/.hoghm/library/agents/hoghm.json"
"$WJ" "$PYW\\python.exe" -X utf8 -B "$(wslpath -w make_plan.py)" "$ENVW\\proj\\plan"
printf '<application>\n  <component name="HoghmSettings">\n    <option name="folder" value="%s" />\n    <option name="python" value="%s" />\n  </component>\n</application>\n' "$ENVW\\stand-in" "$PYW\\python.exe" > "$ENV/config/options/hoghm.xml"
# pictures for the plugin's page: no balloons of IDEA, no update offer, the project tree in the panel's place (its path shows the user's folder), the panel tall (no file open: this IDEA has no Python plugin and would offer one above game.py)
if [ "$ONLY" = pictures ]; then
  cp ../app/guide/agents/hoghm.json "$ENV/proj/game/.hoghm/library/agents/hoghm.json"  # Hoghm's own agent, as a user has it (the pictures never ask it)
  printf '<application>\n  <component name="UpdatesConfigurable">\n    <option name="CHECK_NEEDED" value="false" />\n  </component>\n</application>\n' > "$ENV/config/options/updates.xml"
  printf '<application>\n  <component name="NotificationConfiguration" showBalloons="false" />\n</application>\n' > "$ENV/config/options/notifications.xml"
  printf '<application>\n  <component name="ToolWindowLayout"><![CDATA[{"layouts": {"Custom": {"v2": [\n    {"id": "Project", "order": 1, "anchor": "BOTTOM", "contentUiType": "COMBO", "weight": 0.7},\n    {"id": "Hoghm", "order": 0, "anchor": "BOTTOM", "weight": 0.7, "visible": true, "active": true}\n  ]}}}]]></component>\n</application>\n' > "$ENV/config/options/window.layouts.xml"
fi
# run.sh's list without the MCP server, and more big ones that the panel doesn't need (Air too: fake_air.py plays its command)
OFF="org.jetbrains.completion.full.line com.intellij.searcheverywhere.ml org.intellij.qodana org.jetbrains.kotlin com.intellij.spring com.intellij.spring.boot com.intellij.spring.boot.initializr com.intellij.javaee com.intellij.javaee.el org.jetbrains.plugins.github org.jetbrains.plugins.gitlab
 com.intellij.air JavaScript AngularJS org.jetbrains.plugins.vue com.intellij.react Docker com.intellij.grid com.intellij.compose intellij.ktor com.intellij.microservices.jvm com.intellij.microservices.ui com.intellij.swagger com.jetbrains.restClient
 com.jetbrains.remoteDevServer com.jetbrains.remoteDevelopment com.jetbrains.station training intellij.indexing.shared.core com.intellij.liquibase com.intellij.thymeleaf org.jetbrains.plugins.javaFX com.intellij.diagram com.intellij.mermaid Git4Idea
 org.jetbrains.plugins.gradle org.jetbrains.idea.maven org.jetbrains.idea.gradle.dsl com.intellij.gradle com.android.tools.gradle.dcl org.intellij.groovy org.intellij.groovy.live.templates com.intellij.groovy.scripting tanvd.grazi com.intellij.css
 JUnit TestNG-J Coverage intellij.coverageMcp intellij.debuggerMcp com.intellij.java-i18n com.jetbrains.sh org.toml.lang com.intellij.copyright XPathView intellij.webp intellij.vitejs intellij.webpack intellij.prettierJS intellij.javascript.eslint
 JSIntentionPowerPack jshint tslint com.intellij.stylelint org.intellij.plugins.postcss com.intellij.plugins.webcomponents JavaScriptDebugger com.intellij.chromeConnect com.intellij.platform.charts org.jetbrains.security.package-checker com.intellij.settingsSync
 com.intellij.ja com.intellij.ko com.intellij.zh com.intellij.plugins.eclipsekeymap com.intellij.plugins.netbeanskeymap com.intellij.plugins.visualstudiokeymap org.jetbrains.idea.eclipse ByteCodeViewer org.jetbrains.java.decompiler
 intellij.java.aetherDependencyResolver.plugin com.intellij.dev com.intellij.platform.ssh com.intellij.modules.asyncProfiler HtmlTools"
[ "$MCP" = on ] || OFF="$OFF com.intellij.mcpServer"
printf '%s\n' $OFF > "$ENV/config/disabled_plugins.txt"
# the MCP server on a fixed port, without brave mode; its consent is not given here: if it asks, the tour stops and goes on without it
[ "$MCP" = on ] && printf '<application>\n  <component name="McpServerSettings">\n    <option name="enableMcpServer" value="true" />\n    <option name="mcpServerPort" value="%s" />\n  </component>\n</application>\n' "$MCPPORT" > "$ENV/config/options/mcpServer.xml"
printf 'idea.config.path=%s/config\nidea.system.path=%s/system\nidea.plugins.path=%s/plugins\nidea.log.path=%s/log\n' "$F" "$F" "$F" "$F" > "$ENV/idea.properties"
# JCEF off: with it the IDEA died after 45 s with "insufficient memory"; all together stays under 2 GB
printf '%s\n' -Xmx640m -XX:MaxDirectMemorySize=128m -XX:+UseSerialGC -XX:TieredStopAtLevel=1 -XX:ReservedCodeCacheSize=120m -Dide.browser.jcef.enabled=false -Dhoghm.outside=on -Dide.ui.native.file.chooser=false -Dide.win.file.chooser.native=false \
  "-Duser.home=$ENVW\\home" -Dhoghm.welcome=off -Didea.trust.all.projects=true -Djb.consents.confirmation.enabled=false -Didea.initially.ask.config=never > "$ENV/idea.vmoptions"
printf '%s\r\n' '@echo off' 'setlocal' 'set "E=%~dp0"' 'set "IDEA_PROPERTIES=%E%idea.properties"' 'set "IDEA_VM_OPTIONS=%E%idea.vmoptions"' 'set "USERPROFILE=%E%home"' 'set "HOME=%E%home"' 'set "APPDATA=%E%roaming"' \
  'set "LOCALAPPDATA=%E%local"' 'set "TMP=%E%tmp"' 'set "TEMP=%E%tmp"' "set \"PATH=%SystemRoot%\\System32\"" "set \"HOGHM_AIR_IDE=$FLOWW\\idea-plugin-tests\\fake_air.py\"" 'set "AIR_PLAY=%E%air"' \
  "\"$IDEW\\bin\\idea64.exe\" \"%E%proj\\game\"" > "$ENV/run.cmd"
stop() {  # only this tour's own processes: their command line names its folder
  "$WJ" powershell.exe -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { \$_.CommandLine -like '*hoghm-win-$STAMP*' -and \$_.CommandLine -notlike '*Get-CimInstance*' } | ForEach-Object { 'STOPPED ' + \$_.Name + ' ' + \$_.ProcessId; Stop-Process -Id \$_.ProcessId -Force -ErrorAction SilentlyContinue }" | tr -d '\r' >> "$EVID/stopped.txt"
}
start() { (timeout 3600 "$WJ" cmd.exe /c "$ENVW\\run.cmd" >> "$ENV/console.txt" 2>&1 &); }
start
timeout 3000 "$WJ" "$PYW\\python.exe" -X utf8 -B "$(wslpath -w tour.py)" "$ENVW" "$EVIDW" $([ "$MCP" = on ] && echo --mcp-port $MCPPORT) ${ONLY:+--only $ONLY} | tee "$EVID/tour.txt"; CODE=${PIPESTATUS[0]}
if [ "$CODE" = 3 ] && [ "$MCP" = on ]; then  # a window asks for something: not answered; once more without the MCP server
  echo "A window asked for a consent: the IDEA is ended, and the tour starts again without the MCP server." | tee -a "$EVID/tour.txt"
  cp "$EVID/tour-result.md" "$EVID/first-try.md"; stop; sleep 5
  echo com.intellij.mcpServer >> "$ENV/config/disabled_plugins.txt"; rm -f "$ENV/config/options/mcpServer.xml" "$ENV/home/.hoghm/outside/"ide-*.json
  start
  timeout 3000 "$WJ" "$PYW\\python.exe" -X utf8 -B "$(wslpath -w tour.py)" "$ENVW" "$EVIDW" | tee -a "$EVID/tour.txt"; CODE=${PIPESTATUS[0]}
fi
stop
snapshot > "$ENV/after.txt"; diff -q "$ENV/before.txt" "$ENV/after.txt" >/dev/null && echo "PASS the user's IDEA settings are unchanged" | tee -a "$EVID/tour.txt" || echo "NOTE the user's IDEA settings folder changed (the user's IDEA may be open)" | tee -a "$EVID/tour.txt"
cp "$ENV/log/idea.log" "$ENV/stand-in/calls.log" "$EVID/" 2>/dev/null; cp "$ENV/air/calls.log" "$EVID/air-calls.log" 2>/dev/null; cp "$ENV/console.txt" "$EVID/" 2>/dev/null
grep -E "^TOUR|^PASS the user|^NOTE" "$EVID/tour.txt"
# the tour's folder goes, and only that one: its name and place are checked first
[ "$KEEP" = --keep ] && echo "kept: $ENVW" || python3 -I -c "import pathlib,shutil,sys; p=pathlib.Path(sys.argv[1]); assert p.name == 'hoghm-win-' + sys.argv[2] and p.parent.name.lower() == 'temp'; shutil.rmtree(p)" "$ENV" "$STAMP"
exit "$CODE"
