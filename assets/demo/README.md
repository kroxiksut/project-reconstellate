# Demo material

Curated subset of the project author's 2014 manual reconstruction archive:
real inputs (3D scans and publication drawings), intermediate results
(digitised profiles and section exports) and the finished reconstructions.
Every file is a byte-exact copy of the original, and everything is in
millimetres.

The set serves three purposes:

- demonstration material for the desktop application;
- a licensed real corpus for the raster digitiser: publication drawings
  together with the vectors the author traced from them by hand;
- reference results for profile matching and reconstruction, including two
  alternative reconstructions of the same vessel.

## How the material was produced

The workflow is described in the papers listed under
[Citation](#citation). It was carried out by hand in 2014 with Breuckmann
SmartScan and NextEngine scanners, GIMP, Autodesk Raster Design, AutoCAD and
Rapidform XOR3.

1. A published drawing is cut out together with its scale bar. The pixel size
   is set from the scale bar in GIMP (2.8 px/mm for the Khuzhur plate, 2.96 px/mm
   for the isolated crops), the bar is vectorised first and measured, and only
   then is the technical half of the drawing traced and saved as DXF.
2. The fragment scan is meshed, oriented by the digitised profile or by the
   base, sectioned, and the section is traced with arcs. A circle and an axis
   give a body of revolution; the original scans are laid over it and the body
   is adjusted until they fit.
3. The result is exported as PLY, checked and rendered in MeshLab.

## Layout

| Folder | Object | Contents |
|---|---|---|
| `khuzhur-5-1/` | Khuzhur-5-1 vessel | scan; publication plate with four vessels; profiles `2`–`5` traced from the plate with their isolated crops; two section exports; reconstruction; author's notes |
| `tvorogovo-b120/` | Tvorogovo B120 | nine additional scans; final reconstruction `FULL.ply`; its upper part `Upper.ply`; an earlier and taller version `early/Sosud.ply`; author's notes |
| `baikalskoe-xxvii/` | Baikalskoe XXVII, complex 5 | scans of the wall, base and rim; section exports; two reconstructions of the same vessel |
| `baikalskoe-1-profiles/` | Baikalskoe 1 | publication sheet with four vessels; three isolated technical halves and the profiles traced from them |
| `khara-kharin-2012/` | vessel from Karakorum, Khara-Kharin 2012 | base scan; two reference profiles with their drawings; reconstruction; author's notes |
| `gorodishche-baikalskoe-kv6-stenka/` | wall fragment, Gorodishche Baikalskoe, quarter 6 | scan only; the reconstruction was not exported |
| `kotel/` | bronze cauldron | scan; section export; reconstruction; reconstruction with the original fragment; a render |

The three main Tvorogovo B120 scans (neck, shoulder, base) stay in
[`assets/3d_examples`](../3d_examples) as the frozen assets named in
`docs/research/TVOROGOVO_B120_CANDIDATE_V1.md`.

Each object folder uses the same subfolders where the material exists:
`scans/`, `profiles/`, `sections/`, `reconstructions/`, `notes/` and
`images/`.

## Conventions

- **Units.** Scans, profiles and reconstructions are in millimetres. Scan
  headers name the scanner software (`PLY by OPTOCAT` for Breuckmann,
  `NextEngine ScanStudio`); profile DXF files carry `$INSUNITS = 4`.
- **Scan quality.** The suffix `P` marks the decimated scan that was used for
  reconstruction; it has 6 to 14 times fewer vertices than the full scan `F`.
  Only `P` scans are included.
- **Reference profiles.** Each profile in a `profiles/` folder is one closed
  `LWPOLYLINE` with 24 to 49 vertices. It follows the outline of the wall
  section of the drawing: outer surface, base, inner surface and rim. The
  isolated crop with the same number shows that technical half together with
  its scale bar; the two were checked against each other by overlay.
- **Section exports.** Files in `sections/` were exported from Rapidform XOR
  sketches. They are ASCII DXF with 3D `POLYLINE` entities, no `$INSUNITS`
  and a **decimal comma** in every coordinate, because the program ran under a
  Russian locale. They mix raw section traces (about two hundred vertices) with
  drawn arcs and lines.
- **Reconstructions.** The vessel bodies exported by Rapidform stand along the
  Y axis, with equal X and Z extents. The two cauldron bodies lie along Z.

| Mesh | Extents X × Y × Z, mm |
|---|---|
| `khuzhur-5-1/reconstructions/Khuzhur-5-1-Reconstructed.ply` | 178.3 × 182.2 × 178.3 |
| `tvorogovo-b120/reconstructions/FULL.ply` | 188.0 × 188.1 × 241.0 |
| `tvorogovo-b120/reconstructions/Upper.ply` | 187.6 × 187.6 × 103.4 |
| `tvorogovo-b120/reconstructions/early/Sosud.ply` | 239.0 × 239.4 × 324.5 |
| `baikalskoe-xxvii/reconstructions/on-profiles/ReconstructionWithOutParts.ply` | 149.4 × 177.5 × 149.5 |
| `baikalskoe-xxvii/reconstructions/on-two-parts/ReconstructedOnParts-withOutParts.ply` | 167.8 × 204.3 × 167.8 |
| `khara-kharin-2012/reconstructions/Khara-Kharin-Reconstr.ply` | 329.7 × 474.9 × 329.7 |
| `kotel/reconstructions/reconstruction.ply` | 560.7 × 561.1 × 170.5 |

## What each object shows

- **Khuzhur-5-1.** The section of the scan was compared with four profiles
  traced from a publication plate; profile `2` fitted best and the vessel was
  completed to it. The reconstruction is 182 mm high, profile `2` is 182.8 mm.
- **Tvorogovo B120.** No reference profile was used: neck and shoulder were
  joined, the base was aligned to them, and the missing body was drawn from
  tangent arcs. `early/Sosud.ply` is an earlier hypothesis, a third taller than
  the final `FULL.ply`.
- **Baikalskoe XXVII.** Two reconstructions exist. `on-profiles` follows
  profile `3` of the Baikalskoe 1 sheet (178 mm high against 179 mm of the
  profile); `on-two-parts` is drawn from the scanned rim and base alone and is
  204 mm high. The author's conclusion, recorded in the tutorial video, is that
  the profile-based version is the more accurate one, while the two-part method
  applies when profiles are absent or do not fit.
- **Karakorum.** Only the base survives. Its radius pointed to two vessels
  published in 1965; profile `1` was chosen and the vessel was completed to it.
- **Cauldron.** A bronze vessel whose missing part has no analogue among
  published profiles. The body is completed from the surviving band and is
  about 560 mm wide.

## Notes for tests

- OpenCV's `imread` on Windows returns `None` for a path with non-ASCII
  characters even when the file is valid. Decode file bytes instead, or read
  through the application's raster adapter.
- `baikalskoe-1-profiles/baikalskoe-1-vessels.tif` and
  `khuzhur-5-1/profiles/cheren-plate.tif` are one-bit images; the other TIFF
  files are 8-bit RGB or RGBA.
- Isolated crops `2`–`4` of the Khuzhur plate carry no scale bar. The scale of
  their DXF files comes from the ruler on the plate as a whole.
- `4.dxf` and `5.dxf` of the Khuzhur plate also contain an `IMAGE` entity that
  places the traced crop at 0.3378 mm per pixel, the 2.96 px/mm calibration of
  the author's notes. The geometry is the polyline.
- The scans are fragments in scanner coordinates. No file here asserts a
  transform, a join or a ground-truth assembly; the promotion gate of the
  Tvorogovo B120 research-case candidate is unchanged.

## Permission and licence

The scans and reconstructions were produced by the project author. The
publication drawings are reproduced with the permission of the archaeologist
who owns the material, a co-author of the 2018 paper. The authors ask that
their papers be cited when this material is used.

No open licence is granted for these files yet. Until the project author
records one, they may be used inside this repository for demonstration,
testing and research. The project's code licence does not apply to them.

## Citation

- Virtual reconstruction of ceramic vessels from 3D scans. «Виртуальное
  восстановление сосудов на основе 3D-сканирования». In: «Древние культуры
  Монголии и Байкальской Сибири», proceedings of the V International Conference,
  Kyzyl, part II, pp. 157–161, 2014. The project author.
  <http://www.kronk.spb.ru/library/2014-kyzyl-dkmbs.htm>
- Recreating small missing fragments of ceramic vessels using virtual
  reconstruction and 3D printing. «Воссоздание малых недостающих фрагментов
  керамических сосудов с помощью методов виртуальной реконструкции и 3D-печати».
  In: materials of the «Виртуальная археология» forum, the State Hermitage,
  St. Petersburg, pp. 109–114, 2018. The project author and A. V. Kharinsky.
- Киселев С. В., Евтюхова Л. А., Кызласов Л. Р., Мерперт Н. Я., Левашова В. П.
  «Древнемонгольские города». Москва: Наука, 1965, p. 106: the two vessels used
  as references for Khara-Kharin 2012 (`khara-kharin-2012/profiles`).
- `khuzhur-5-1/profiles/cheren-plate.tif`: a publication plate titled
  «Погребения череньхинского типа — V–IX вв.». The source publication is to be
  confirmed by the project author.
- `baikalskoe-1-profiles/baikalskoe-1-vessels.tif`: a publication sheet with
  four vessels of Baikalskoe 1. The source publication is to be confirmed by
  the project author.

## Not included

Full-resolution `F` scans, reconstructions with the fragments merged in,
Rapidform projects (`.xrl`), `.prc` files, MeshLab camera projects, the
tutorial videos and the research papers stay in the author's archive and are
available on request.

## Inventory

Every file with its original path in the author's archive, its size and its
SHA-256, in path order.

| Path | Original path | Bytes | SHA-256 |
|---|---|---:|---|
| `khuzhur-5-1/scans/2014-01-27-Khuzhur-5-1-P.PLY` | `Khuzhur-5-1/2014-01-27-Khuzhur-5-1-P.PLY` | 8,531,705 | `84a77f82ccbdb8ae9c470e422c580563ea3bd0ef8d4f37f179716f771b3c08dd` |
| `khuzhur-5-1/profiles/cheren-plate.tif` | `Khuzhur-5-1/Cheren (2).tif` | 760,740 | `4ad4cb79a5402d1ee08f55ab639344c1984c435cf16968a60f8b3223e78dad48` |
| `khuzhur-5-1/profiles/cheren-plate-small.tif` | `Khuzhur-5-1/Cheren.tif` | 211,670 | `b16a4922cadb93f5986cc69ff5fbde12f52831d8480cabd4591b27424bcc5026` |
| `khuzhur-5-1/profiles/isolated/1.tif` | `Khuzhur-5-1/Исходные профили/1.tif` | 3,508 | `78dfdb850717e3fdd94a831757c3101a2b077a892329238c0c314557ad5b1341` |
| `khuzhur-5-1/profiles/isolated/2.tif` | `Khuzhur-5-1/Исходные профили/2.tif` | 15,336 | `2994253da7fbaa0ae63f26716c87bd1a68a9d23ea316204d9f7e70df49a60957` |
| `khuzhur-5-1/profiles/isolated/3.tif` | `Khuzhur-5-1/Исходные профили/3.tif` | 14,930 | `89147cf974687ce35b28a2e00361365ce327bbfcc6709a16314f9cd2ee6ebf43` |
| `khuzhur-5-1/profiles/isolated/4.tif` | `Khuzhur-5-1/Исходные профили/4.tif` | 5,902 | `78888711fbcb17bc35c996f8dc883d5cf739192db4a776f1485a6466db7a09a1` |
| `khuzhur-5-1/profiles/isolated/5.tif` | `Khuzhur-5-1/Исходные профили/5.tif` | 16,310 | `b59767d9be98e65bb89dea59eb77d01ba86e652c44c4ba80a632c18ca0b2e4f2` |
| `khuzhur-5-1/profiles/2.dxf` | `Khuzhur-5-1/2.dxf` | 129,146 | `96723ff53f3bc352400649c92a6bc63dabf75ded25e6066f8d4e238005f6f51d` |
| `khuzhur-5-1/profiles/3.dxf` | `Khuzhur-5-1/3.dxf` | 134,139 | `13b1d7279c494cd9ec97eb88246738d2c528adc0c61d3f6672faa2e8387a7358` |
| `khuzhur-5-1/profiles/4.dxf` | `Khuzhur-5-1/4.dxf` | 129,956 | `733f500047a88c5a56b25b29ab14df8fbcb1ebedc9ce776abc0dba949c9bb4aa` |
| `khuzhur-5-1/profiles/5.dxf` | `Khuzhur-5-1/5.dxf` | 138,110 | `a544fab5f2d65c6e0393e0275632c2ab6d0ce473cdca1d08e6c22f0c5835b485` |
| `khuzhur-5-1/sections/Khuzhur-prof.dxf` | `Khuzhur-5-1/Khuzhur-prof.dxf` | 16,267 | `83068096d1aefb758e6abc95aad1993c01dfc0c82647d9c1c3c07b30e787a55d` |
| `khuzhur-5-1/sections/Khuzh-prof.dxf` | `Khuzh-prof.dxf` | 18,766 | `82f02be56c121c25887392777ab097cb819af2d9567bbca96ce985ec9e96e6ec` |
| `khuzhur-5-1/reconstructions/Khuzhur-5-1-Reconstructed.ply` | `Khuzhur-5-1/Khuzhur-5-1-Reconstructed.ply` | 5,076,169 | `20f83f6f4ff881332536df0237b9cf7a97112e601e193f819c5b2faf7e194ef4` |
| `khuzhur-5-1/notes/khuzhur-5-1-notes.docx` | `Khuzhur-5-1/Заметки.docx` | 18,573 | `e1e76a5dd2f6ffbc2cee7b4ea2704cf69a2afa581586ec77469d7a8d1f8a880d` |
| `tvorogovo-b120/scans/2014-02-05-Tvorogovo-B120-vFleksura-P.PLY` | `Tvorogovo-B120/Дополнительные сканы/2014-02-05-Tvorogovo-B120-vFleksura-P.PLY` | 280,243 | `38fcf9f712b5416aa82b5213d34ccaad290b92b3a86611a00eeb9cc94cdd382f` |
| `tvorogovo-b120/scans/2014-02-05-Tvorogovo-B120-vSvod-P.PLY` | `Tvorogovo-B120/Дополнительные сканы/2014-02-05-Tvorogovo-B120-vSvod-P.PLY` | 507,918 | `4e6d5f95cf2d39092159271eb3327c3255d5a219d4f888b1b77a0179758fc1ee` |
| `tvorogovo-b120/scans/2014-02-05-Tvorogovo-B120-vSvod2-P.PLY` | `Tvorogovo-B120/Дополнительные сканы/2014-02-05-Tvorogovo-B120-vSvod2-P.PLY` | 520,253 | `2f60fa426e639401d0f16b704e74bce0ec1580650464e246f26ccc9ae4cfc48d` |
| `tvorogovo-b120/scans/2014-02-06-Tvorogovo-B120-stenka-P.PLY` | `Tvorogovo-B120/Дополнительные сканы/2014-02-06-Tvorogovo-B120-stenka-P.PLY` | 732,888 | `ef81df92d51c0d4149b047b5c08790c50a11baf61a424cdff6a51e9e3ce3b87a` |
| `tvorogovo-b120/scans/2014-02-06-Tvorogovo-B120-stenka2-P.PLY` | `Tvorogovo-B120/Дополнительные сканы/2014-02-06-Tvorogovo-B120-stenka2-P.PLY` | 717,074 | `43a7c86e11d29b48f637e4341809903bf3b9f72291e6528813f54a1fe387f2e9` |
| `tvorogovo-b120/scans/2014-02-06-Tvorogovo-B120-stenka3-P.PLY` | `Tvorogovo-B120/Дополнительные сканы/2014-02-06-Tvorogovo-B120-stenka3-P.PLY` | 560,883 | `ac748dc3fd35a9e65cc6548d18552f6e241b908bf845e0f3db04c6495a07315a` |
| `tvorogovo-b120/scans/2014-02-06-Tvorogovo-B120-stenka4-P.PLY` | `Tvorogovo-B120/Дополнительные сканы/2014-02-06-Tvorogovo-B120-stenka4-P.PLY` | 437,753 | `c9ffd5251a01b807799342b0eda5fa78b0220d8399e5eabfdca8120fc43eda2e` |
| `tvorogovo-b120/scans/2014-02-06-Tvorogovo-B120-vFleksura2-P.PLY` | `Tvorogovo-B120/Дополнительные сканы/2014-02-06-Tvorogovo-B120-vFleksura2-P.PLY` | 172,630 | `6c7d72477a90f45a76e7cc570fda8e7f00c680128b3aa87609ba0ca9d988d9bd` |
| `tvorogovo-b120/scans/2014-02-10-Tvorogovo-B120-stenka5-P.PLY` | `Tvorogovo-B120/Дополнительные сканы/2014-02-10-Tvorogovo-B120-stenka5-P.PLY` | 293,472 | `6810291db8a62958f7e434ce504c23275ac8745eb902b716908d87d93e714813` |
| `tvorogovo-b120/reconstructions/FULL.ply` | `Tvorogovo-B120/FULL.ply` | 8,462,369 | `b916f5b85a14ed5fb0b6b6e79b60c3006d8057e93bfcc5ff084bccaf96ad103e` |
| `tvorogovo-b120/reconstructions/Upper.ply` | `Tvorogovo-B120/Upper.ply` | 4,431,019 | `003daa483e7e67b4f5fc0004da518081c7be7e2805334a207c773c7b7dee131e` |
| `tvorogovo-b120/reconstructions/early/Sosud.ply` | `Tvorogovo-B120/раннее/Sosud.ply` | 14,086,767 | `5a95d6dfbf4b7555d7148af8a6c047ed42e206a9d1e75f6739e9862235fc8fb0` |
| `tvorogovo-b120/notes/tvorogovo-b120-notes.docx` | `Tvorogovo-B120/Заметки.docx` | 15,651 | `a83387a1369ed8be0d7169f94d5536e9c132e29c80dc39cae40a603de2ec7bd3` |
| `baikalskoe-xxvii/scans/2014-02-12-Baikalskoe-XXVII-2000-kompl5-Bstenka-P.PLY` | `Baikalskoe XXVII/2014-02-12-Baikalskoe-XXVII-2000-kompl5-Bstenka-P.PLY` | 2,027,503 | `ad3e24fe75cfddb1948ff74aa9857336e9b421074bdc97a965e729dccce13b6b` |
| `baikalskoe-xxvii/scans/2014-02-12-Baikalskoe-XXVII-2000-kompl5-dno-P.PLY` | `Baikalskoe XXVII/2014-02-12-Baikalskoe-XXVII-2000-kompl5-dno-P.PLY` | 1,952,538 | `0a387f2987f36400e3117644860ed19f3dc11faabedcb5b9b33a83605fc9e353` |
| `baikalskoe-xxvii/scans/2014-02-12-Baikalskoe-XXVII-2000-kompl5-ustie-P.PLY` | `Baikalskoe XXVII/2014-02-12-Baikalskoe-XXVII-2000-kompl5-ustie-P.PLY` | 487,996 | `72da36b3f6338b2e5dd4c78beab8d9089de043f5658561039912719510d86b2f` |
| `baikalskoe-xxvii/sections/dno.dxf` | `Baikalskoe XXVII/Реконструкция на основе двух частей/dno.dxf` | 10,106 | `96173bf5af833a8be9858f39acf8b583c70328d731ca591fee07433029e53ee0` |
| `baikalskoe-xxvii/sections/ustie.dxf` | `Baikalskoe XXVII/Реконструкция на основе двух частей/ustie.dxf` | 24,044 | `e41401344231cd26189a5d499eb05bdc2169382e7d899297a49f9d25cb29875b` |
| `baikalskoe-xxvii/sections/profile-reconstruct.dxf` | `Baikalskoe XXVII/Реконструкция на основе двух частей/profile-reconstruct.dxf` | 212,379 | `9a089ea1b0fe54c6543be3cc79baf3378549d9197115a428359e1276bc4f6a6a` |
| `baikalskoe-xxvii/reconstructions/on-profiles/ReconstructionWithOutParts.ply` | `Baikalskoe XXVII/Реконструкция на основе профилей/ReconstructionWithOutParts.ply` | 9,179,091 | `af9b1bc56bd40bb5fd29765246addb11674038f2e1a27d85eee307971d3ac4e8` |
| `baikalskoe-xxvii/reconstructions/on-two-parts/ReconstructedOnParts-withOutParts.ply` | `Baikalskoe XXVII/Реконструкция на основе двух частей/ReconstructedOnParts-withOutParts.ply` | 4,972,302 | `a23d925d07d95fe0fb6af6749f312cf21017f1fb324adc060cb0c765235256f2` |
| `baikalskoe-1-profiles/baikalskoe-1-vessels.tif` | `Байкальское 1. Профили/Байкальское 1 сосуды.tif` | 218,490 | `66f80a0823480da84b15856b03b4051a7567437e4ae93c4df82e5f9a2f62433e` |
| `baikalskoe-1-profiles/isolated/1.tif` | `Байкальское 1. Профили/1.tif` | 53,578 | `ebe66a325f493320b65ee2e9a23f8a182525a159d1a32424edf609c9390afce9` |
| `baikalskoe-1-profiles/isolated/2.tif` | `Байкальское 1. Профили/2.tif` | 51,854 | `3533df51f65aea131c00922cbb3f3abc77c602908a03fc8e1e24920fb0dee682` |
| `baikalskoe-1-profiles/isolated/3.tif` | `Байкальское 1. Профили/3.tif` | 57,512 | `c8b0dbde04e5234a2d2282ce120e50e45984405182e20d336625093a991f5967` |
| `baikalskoe-1-profiles/1.dxf` | `Байкальское 1. Профили/1.dxf` | 128,327 | `fdc8fe1d70654c17109e73ae20be42b846c3ba5203891f97a3e9c68b072cb673` |
| `baikalskoe-1-profiles/2.dxf` | `Байкальское 1. Профили/2.dxf` | 129,281 | `bff11fa736f449b20af30b2f0581601ac0a6bd06b59b220416d0ca6777dff4b7` |
| `baikalskoe-1-profiles/3.dxf` | `Байкальское 1. Профили/3.dxf` | 129,761 | `501045b588942715bb4725cec65a4acef87c5e3a2462bd90d6c4f2de546c37db` |
| `khara-kharin-2012/scans/2014-02-05-Khara-Kharin-2012-dno-P.PLY` | `Khara-Kharin 2012/2014-02-05-Khara-Kharin-2012-dno-P.PLY` | 4,126,302 | `bb08db12ae69dea1a8a2bd4c3ff21220a8aeb7a1e93ef0d77dcf62db17f4c250` |
| `khara-kharin-2012/profiles/1.JPG` | `Khara-Kharin 2012/1.JPG` | 33,432 | `cd85f22e17992a36f478991d5ff6e617971f5f7beaa8aaf55661d5230789261b` |
| `khara-kharin-2012/profiles/2.JPG` | `Khara-Kharin 2012/2.JPG` | 30,808 | `e0819445de38a2c3c7c8792e1df48d44b78025b432609c0a40fd152e5f76dbf2` |
| `khara-kharin-2012/profiles/1.dxf` | `Khara-Kharin 2012/1.dxf` | 128,487 | `d132a0f6ef7d8f027875411c7eae0951b47453342925647edcaedec3fcd3a9b9` |
| `khara-kharin-2012/profiles/2.dxf` | `Khara-Kharin 2012/2.dxf` | 128,192 | `70b57f74930b39bc7c04096a5bdd47f734ead7a33714da3e2292dd874138ae50` |
| `khara-kharin-2012/reconstructions/Khara-Kharin-Reconstr.ply` | `Khara-Kharin 2012/Khara-Kharin-Reconstr.ply` | 4,788,091 | `993a5fe991a311672a65328b479d33f9db6b91ec4ab7f1ad3c891086122da704` |
| `khara-kharin-2012/notes/khara-kharin-2012-notes.docx` | `Khara-Kharin 2012/Заметки.docx` | 13,842 | `022b19025e25a30822b566a4e27c87af53ee83152ebb9fd94a636f22b2350fc6` |
| `gorodishche-baikalskoe-kv6-stenka/scans/2014-02-05-gor-baik-kv6-stenka-P.PLY` | `Городище Байкальское кв6 стенка/2014-02-05-gor-baik-kv6-stenka-P.PLY` | 5,639,341 | `880145c5699ecc2a5fb20eed3976ba923e84b20caebadfa9fa279e1b9a41d60c` |
| `kotel/scans/kotel.ply` | `kotel/kotel.ply` | 2,754,406 | `e8c49498d48ab9bffda47906d6cf2eeeb4b030b5635d9fc5824882d68d7b3fae` |
| `kotel/sections/def.dxf` | `kotel/def.dxf` | 49,404 | `62bb97786348972bba52d2c32967c2f7f961e08cd5572a6f2da2d7da71128ac4` |
| `kotel/reconstructions/reconstruction.ply` | `kotel/reconstruction.ply` | 6,904,505 | `782f920d14e64226400ea21e28969a816d17a9ccf41687938f2ecf5264f31feb` |
| `kotel/reconstructions/reconstruction+original.ply` | `kotel/reconstruction+original.ply` | 8,484,942 | `77e1a94d8f9189ca992568145701e8ff2d35a7c1d570075ceef96faba1e304ef` |
| `kotel/images/reconstruction+original.jpg` | `kotel/reconstruction+original.jpg` | 82,079 | `5b7d535c5efee38bcb31a5d08efab890a1b4522556e550e2db6fbf4e3e0867f2` |
