# Contributing

Bug reports, fixes and test results from other consoles are welcome.

- **Something broke?** Choose **Start > Report a problem** in the browser, copy the report to
  your phone, and attach it to an issue. It has the console, the system and the log, without
  addresses. Add the address of the page if it is about a website.
- **A site looks wrong?** Check [what does not work](README.md#what-works-and-what-does-not) first.
  Reduced examples get fixed fastest.
- **Code:** see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md). `make test` has to pass, and
  a fix should come with a check that fails without it.

Please keep in mind:

- The console has 1 GB of memory and four slow cores. Speed counts more than completeness.
- The app uses only Python's standard library (3.7 or newer) and the SDL2 on the console.
- No workarounds for "are you human" checks or copy protection, and no links to
  copyrighted ROMs.
