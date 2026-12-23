# What Main must know
- Before the first run the folder `project` must become an Ignite checkout, once: `bash ship/setup.sh JAVA17-FOLDER MVN` in that folder. The user runs it, because it fetches Ignite 2.17.0 from GitHub, once; it builds Ignite's core and puts a private remote and a UAT into the folder `lab` beside `project`.
- Every step is a command of `project/ship/ship.py`; `python3 ship/ship.py stop` ends all servers.
- The build refuses changed tests, a changed `pom.xml` and a changed `ship.py`: the repairing agent can't make a test green by changing it.

# What we have learned
Nothing yet. Write decisions, facts and open questions here, one short line each.
