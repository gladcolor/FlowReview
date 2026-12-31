# The whole project, before any one function

![The project overview: what the project is for, its ways in, what it reads and writes, and what is being changed](overview.png)

Flow Review reads the Python source of the folder you have open. It does not
import it and does not run it. The overview lists:

- the **ways in**: scripts and functions nothing else calls;
- what is **read and written**: files, environment variables, command-line options;
- **what is being changed**: every change you asked for and where it stands.

Everything it keeps goes into one folder, `.flowreview` in the project (or the
folder named by the setting `flowReview.storeLocation`). Nothing else is written.
