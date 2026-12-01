# Watermark fonts: source, licence, hash

Bundled for the Studio watermark (`media/watermark.py`). All are SIL Open Font License 1.1 families from the Google Fonts repository
(<https://github.com/google/fonts>, branch `main`, downloaded 1 Dec 2026). The licence text for each family sits next to the font. Inter and Anton are
bundled with the Shorts renderer (`rendering/shorts/fonts`). The files are used only as font data (loaded with Pillow); nothing is executed.

| File | Family | Upstream path | Licence file | sha256 |
|---|---|---|---|---|
| `BebasNeue-Regular.ttf` | Bebas Neue | `ofl/bebasneue/BebasNeue-Regular.ttf` | `BebasNeue-OFL.txt` | `08e4623805102d819f58601e46e345648846075e363b2ceb23313c2d1c83ec73` |
| `Montserrat-Variable.ttf` | Montserrat | `ofl/montserrat/Montserrat[wght].ttf` | `Montserrat-OFL.txt` | `0f7b311b2f3279e4eef9b2f968bcdbab6e28f4daeb1f049f4f278a902bcd82f7` |
| `NotoSansDevanagari-Variable.ttf` | Noto Sans Devanagari | `ofl/notosansdevanagari/NotoSansDevanagari[wdth,wght].ttf` | `../../../rendering/kahani/fonts/NotoSansDevanagari-OFL.txt` | `14ec4af41f27482216d1c2229f417ff9b1425e1babb014e57d1d40d03229853e` |
| `OpenSans-Variable.ttf` | Open Sans | `ofl/opensans/OpenSans[wdth,wght].ttf` | `OpenSans-OFL.txt` | `36643644f318a812aab2d2ed3bb98f8cf0872527f835fe9398d95fe6b9adb878` |
| `Oswald-Variable.ttf` | Oswald | `ofl/oswald/Oswald[wght].ttf` | `Oswald-OFL.txt` | `5b38c246e255a12f5712d640d56bcced0472466fc68983d2d0410ec0457c2817` |
| `PlayfairDisplay-Variable.ttf` | Playfair Display | `ofl/playfairdisplay/PlayfairDisplay[wght].ttf` | `PlayfairDisplay-OFL.txt` | `c40f2293766a503bc70cce9e512ef844a4ccb7cbcde792fe2ea31d191917d8d6` |
| `Poppins-Bold.ttf` | Poppins | `ofl/poppins/Poppins-Bold.ttf` | `Poppins-OFL.txt` | `983676516167748b74de6f4771fb384c664fd913acb8b471122ecacf5da5ea6c` |
| `Poppins-ExtraBold.ttf` | Poppins | `ofl/poppins/Poppins-ExtraBold.ttf` | `Poppins-OFL.txt` | `f2ab17c1a63a0ecc12c2461848fc8a469395e3cd2d641803e889c643d9f958e1` |
| `Poppins-Light.ttf` | Poppins | `ofl/poppins/Poppins-Light.ttf` | `Poppins-OFL.txt` | `650ba57fa99d12ec40c31ccfb680be656be4497fbe14164617d67e32ffe9cd46` |
| `Poppins-Medium.ttf` | Poppins | `ofl/poppins/Poppins-Medium.ttf` | `Poppins-OFL.txt` | `90373e7d838d32468438fc3e152dca0bdb12edcab99ea639f158790b1ba1fd05` |
| `Poppins-Regular.ttf` | Poppins | `ofl/poppins/Poppins-Regular.ttf` | `Poppins-OFL.txt` | `7e65201e9b79159e2300267cc885e16c8dcef2424cdfa09a29bfb0980a94a7ba` |
| `Roboto-Variable.ttf` | Roboto | `ofl/roboto/Roboto[wdth,wght].ttf` | `Roboto-OFL.txt` | `d7598e12c5dbef095ff8272cfc55da0250bd07fbdecbac8a530b9b277872a134` |

Italics are a synthetic slant of the chosen font (a shear in the renderer), so no italic files are bundled. Devanagari text always uses Noto Sans Devanagari
because the Latin families have no Devanagari letters.
