# The panel from outside

Programs on this PC (tests, the release workflow, a video) can use the Hoghm panel as a person does: see it, press its buttons, write into its fields, answer its windows. Nothing else.
Client: `python tools/outside.py COMMAND` (standard library only, Windows and Linux). Code: `OutsideServer.java` (the door), `OutsideIde.java` (the calls), `OutsideParts.java` (the parts), `OutsideService.java` (on and off).

## On and off
- **Off by default.** On when Settings | Tools | Hoghm has the tick "Let programs on this PC use this panel (for tests and videos)", or when IDEA was started with `-Dhoghm.outside=on` (then the tick is set and can't be taken off). The tick works when Apply is pressed: no restart.
- It opens when the first project opens. One per IDEA; it closes with IDEA.
- **Only this PC:** HTTP on `127.0.0.1`, a port that the system chooses. At the start the door writes `HOME\outside\ide-PID.json` = `{"port", "token", "pid", "version", "started"}` (HOME = the Hoghm home of the settings; written to a `.tmp` file, then renamed). The file goes when IDEA closes or the tick is taken off. The token is 32 random bytes in hex, new at each start. It is never written to a log; the port is.
- **Every request** needs `Authorization: Bearer TOKEN`, else 401. A request with an `Origin` header, or with a `Host` other than `127.0.0.1:PORT` or `localhost:PORT`, gets 403 before the token is looked at: no web page can use it.
- JSON in UTF-8 both ways; pictures are PNG. Errors: `{"error": "a sentence"}` with 400 (wrong call), 401, 403, 404 (no such project, part, row, window, notice), 405 (GET or POST), 409 (not shown, not enabled, a window is open in front of the panel), 413 (more than 1 MB), 503 (IDEA did not answer within 10 seconds), 500.
- **It only does what a person can do with the panel and its windows.** No command of its own, no files, no code.

## Calls
`project` = the name or the folder of an open project; left out = the only open one. `name` = the name of a part (`hoghm.…`), as `ref` in the list of parts.

| Call | What |
|---|---|
| `GET /v1/hello` | `{version, projects[{name, folder, shown}]}`: shown = the Hoghm window can be seen |
| `POST /v1/show {project, page?}` | shows the Hoghm window; page `hoghm`, `workflows`, `library` presses that tab |
| `GET /v1/panel?project=` | `{project, shown, page, dialog, notices[], parts[]}`. dialog = the title of a window that is open in front of it, or null. notices: the two lines below the tabs, `{name, shown, kind: works|good|problem, text, choices[{name, text}]}` |
| `POST /v1/press {project, name, row?, clicks?, right?, column?}` | presses a button, link, tab, tick, menu item or a choice of a notice line. Answers **at once**; what the press opens (a window, a menu) comes a moment later |
| `POST /v1/type {project, name, text, enter?}` | writes into a field (its text is replaced); enter = then the key Enter, with what it does there |
| `POST /v1/choose {project, name, item}` | the row of a list, table or combo box whose text is equal, else the only one that contains it |
| `GET /v1/dialogs` | the open windows of this IDEA: `{dialogs[{id, title, modal, text, buttons[{text, name, enabled}], parts[]}]}` |
| `POST /v1/dialog {dialog?, type?: {name?, text, enter?}, choose?: {name, item}, press?, close?}` | in this order: types into a field (no name = the only field), chooses, presses a button by its name or its words (Yes, No, OK, Cancel, Delete for good, …), or a part as `/v1/press` does: `press: {name, row?, clicks?, right?, column?}` (a tick in a table: row and column); close: true = the key Escape. dialog = id or title; left out = the only one, or the only modal one |
| `POST /v1/settings {project}` | opens Settings at Tools \| Hoghm; then it is one of the dialogs |
| `GET /v1/notices` | Hoghm's notices since the door opened: `{notices[{id, project, title, text, actions[], expired, at}]}` |
| `POST /v1/notice {id, action}` | presses an action of a notice (Answer, Open) |
| `GET /v1/editor?project=` | `{open[paths], chosen, line}`: the files open in the editor, the chosen one, its caret line |
| `GET /v1/picture?project=&what=panel\|dialog\|ide&name=` | PNG. panel: the panel, or the part `name`; dialog: the window `name` (id or title); ide: the window of the project |

**A part:** `{ref, name, kind, text, tip, enabled, shown, selected, x, y, w, h}`, and `rows[]` and `chosen` for lists, tables, combo boxes and the picture (its steps: also `steps[]` with their names); `open: true/false` for a line that folds something out; `menu: true` for an item of an open popup menu.
- kind: `button link tab menu-item field text list table check picture label other`. `other` = a named container (`hoghm.turn`, `hoghm.hello`, `hoghm.dashboard.card`…); its `text` = all words in it.
- `ref` is unique: the name, `name#2` for the second part with the same name (the cards' Open buttons, the files of a step), `?kind#N` for a part without a name (then `name` is null). A shown button, link or menu item of the panel without a name is a fault.
- `shown`: it can be seen, or brought into sight with a scroll bar (the press scrolls to it). x, y from the top left corner of the panel, or of the window.
- The rows of a table are its cells joined with ` | `, a tick `[x]` or `[ ]`.
- Open popup menus of the panel (the gear, the menu of a run, of a step) are listed after the parts; their items can be pressed. A press on anything else closes them first, as a click beside them does.

**Rows:** `press {name, row}`: a list or table: double click on the row; the picture: one click on the step (`row` = its title or its name), which opens its menu. `clicks: 1|2` says it otherwise. `right: true`: right click (the menu of a run in the list, of a step). `column: N` with a table: a click on that cell; a tick there is switched.

**Rules:** all Swing work runs on the Swing thread, also while a window is open (`ModalityState.any()`), with a time limit of 10 s. Mouse events go to the part itself, not to the screen. Pictures are painted from the parts (`printAll` into an image), never taken from the screen: no other window of the user can be in them. A part of the panel can't be pressed while a modal window is open in front of it (409): answer the window first.

## Client
```
python tools/outside.py [--hoghm-home DIR] [--ide FILE] [--project P] COMMAND
  hello | panel | show [--page P] | press NAME [--row R] [--clicks N] [--right] [--column N] | type NAME TEXT [--enter] | choose NAME ITEM
  dialogs | dialog [--dialog D] [--press TEXT] [--field NAME] [--text T] | notices | notice ID ACTION | editor | picture FILE [--what W] [--name N]
  settings | wait NAME [--text T] [--gone] [--seconds S]
```
It takes the newest `ide-*.json` of `--hoghm-home` (else `HOGHM_HOME`, else `~/.hoghm`) whose process lives. `wait` asks for the panel every 0.3 s until the part is shown (with these words in its text or rows), or is gone. Exit code 0, 1 = wait ran out of time, 2 = refused (the reason on stderr).

## Tests
`idea-plugin/src/test/java/dev/hoghm/idea/OutsideChecks.java` (with `build.py`): no token, a wrong token, another Host, Origin, an unknown name, not enabled, not shown, the JSON of the parts. `tests/test_outside.py`: the client against a small played server. `idea-plugin-tests/tour.sh`: a throwaway IDEA with a window in which every part of the panel is pressed once.
