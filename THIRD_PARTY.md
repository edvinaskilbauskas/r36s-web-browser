# Third-party software

The browser itself is under the [MIT license](LICENSE). A release also contains
these projects, under their own terms:

| Project | Used for | License |
| --- | --- | --- |
| [QuickJS-ng](https://github.com/quickjs-ng/quickjs) | JavaScript engine | MIT |
| [linkedom](https://github.com/WebReflection/linkedom), with a [patch](native/jshost/linkedom.patch) and its dependencies | DOM for page scripts | ISC and others |
| [core-js](https://github.com/zloirock/core-js) | newer JavaScript features | MIT |
| [litehtml](https://github.com/litehtml/litehtml), with a [patch](native/pagehost/litehtml.patch) | CSS and layout | BSD 3-Clause |
| [Gumbo](https://github.com/google/gumbo-parser), as part of litehtml | HTML parser | Apache 2.0 |
| [nanosvg](https://github.com/memononen/nanosvg) | SVG icons | zlib |
| [FreeType](https://freetype.org) | drawing text | FreeType License |
| [Brotli](https://github.com/google/brotli), the decoder | unpacking fonts of websites | MIT |
| [libarchive](https://libarchive.org) | reading .7z and .rar files | BSD 2-Clause |
| [liblzma](https://tukaani.org/xz/), the decoder | the same | 0BSD |
| [Font Awesome Free](https://fontawesome.com), a selection | icons in the bar and the menu | [OFL 1.1](app/fonts/LICENSE-FontAwesome.txt) |
| DejaVu and Liberation fonts | text | [DejaVu](app/fonts/LICENSE-DejaVu.txt), [OFL 1.1](app/fonts/LICENSE-Liberation.txt) |

The page "Free games" lists games that others made. The games are not included: the browser downloads one when you ask for it, from the
databases of [Homebrew Hub](https://hh.gbdev.io). Included are small pictures of them, in `app/covers.zip`, each under the license of
its game. [app/homebrew.py](app/homebrew.py) names the maker, the license and the website of every game.

The programs on the page "Apps and ports" are not included either. The browser downloads one when you ask for it, from the releases of
[PortMaster](https://portmaster.games), each with its own license inside. [app/apps.py](app/apps.py) has the list.

Full license texts: [app/js/LICENSES.txt](app/js/LICENSES.txt),
[app/render/LICENSES.txt](app/render/LICENSES.txt), [app/unpack/LICENSES.txt](app/unpack/LICENSES.txt) and [app/fonts](app/fonts). They
are part of every release.

SDL2, SDL2_ttf, SDL2_image and Python are not included; the console's system has them.
