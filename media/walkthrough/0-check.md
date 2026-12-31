# See what an assistant changed

![A changed function of an image pipeline step by step, with the picture each step gave before the change and gives now, and a step whose result nothing uses](check.png)

Let an assistant change your Python code. When it stops writing, the check is
made **by itself**, by rules: the verdict stands in the status bar and the page
opens beside your editor. Nothing is run and nothing is written into the project.

- **What it really gave**: a recorded run from before the change beside one from
  after it. *Run it again…* asks before it runs your code.
- **What steers it**: the defaults and numbers that are other ones than before.
- **How it works now**: each changed function step by step. Press a step to see
  where its values come from and where they go.
- **It is meant** and **Have it repaired…** answer what the check found.

Press **I have seen this** when you are done. The next check starts from there.

The folder has to be a Git repository. The setting `flowReview.afterChange`
says whether the page opens (`open`), only the status bar tells you (`status`),
or nothing happens by itself (`off`).
