# An exact chain with Apache Ignite: race, repair, deploy to UAT
**Take it when** the way is fixed and every step is a command that says yes or no: build, unit tests, start here, race test, commit, OK, push, deploy, test there. An agent comes only when something is red.

The story: a small ticket sale as a new module inside Ignite 2.17.0. Its first version is simple code with Ignite's default settings. Alone it works; with 32 buyers on three servers it sells more tickets than there are seats.

| What you need | Look at |
|---|---|
| a command that decides the way | `says: ["green", "red"]` on every test; a crash of the command is neither, then the step fails and the user decides |
| an agent only when something is red, and then everything again **from the build** | `repair`: `when` tested is red, `back` to `build` until tested is green |
| "what was tested is what goes out" | `tested` always runs: are all tests green for exactly this build number? `commit`, `push`, `deploy` and `uat` compare the number too |
| a push or a deploy that is never done twice | `ship.py`: each first looks whether it is there already; two deploys at the same time wait for each other |
| servers that stay on over several steps | they run as services of the user (systemd), not as children of the step |
| the way back | `undo`: UAT gets the version before and its data again; then `repair2` and the whole chain, with a new OK |
| tests that the agent can't bend | `build` refuses when a test, a `pom.xml` or `ship.py` was changed |

**The race test** (`src/test/.../race/Race.java`, rules in `CONTRACT.md`): 3 servers, 4 shops (a program each) with 8 threads, 1,920 orders for 1,800 seats in 3 events, every third order sent by two threads at once. Then the same with one server killed after a third of the orders. The data is on disk, as on UAT: in memory a crash inside Ignite was not seen that UAT had nearly every time. A judge compares what the shops were told with what is in the cluster. 8 and 4 rounds, because a rare race shows itself only now and then.

**To try it** (Linux with systemd, Java 17, Maven; about 1 GB): open it as a workspace (`workspace open ignite-race`). Then once, in its folder `project`: `bash ship/setup.sh JAVA17-FOLDER MVN`. It makes that folder a checkout of Ignite 2.17.0 with the ticket sale in it, builds Ignite's core, and puts a private "remote" and a "UAT" into the folder `lab` beside it; nothing can reach Apache's repository afterwards. Then start the plan. `python3 ship/ship.py stop` ends all servers.

**For your own project** keep the plan and write your own `ship.py`: one command for each step.
