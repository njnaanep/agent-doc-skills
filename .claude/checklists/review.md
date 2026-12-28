# Review checklist

The reviewer goes through this list for every change and skips what the change does not touch.

- **Guard:** can a request that writes get through by a way the change opens? Does each new way have a case in `tests/support.py`, run with the guard and without it?
- **Secrets:** can a password reach a file, an argument, an error message or a picture?
- **Refusals:** does anything that was refused now pass with a warning, or by default?
- **Independence:** does a skill assume something about one product, framework, operating system or code host?
- **On its own:** does each skill folder still work when it is copied out alone? Nothing in it may import from outside it.
- **Instructions:** do `SKILL.md`, the references and the scripts' own help still say what the scripts do?
- **Tests:** would they fail without the change?

Definition of Done: `Documentation/definition-of-done.md`
