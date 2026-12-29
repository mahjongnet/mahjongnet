# How MahjongNet learned to read tiles

`mahjongnet/static/vision.bin` has two small networks. One finds the tiles in a photo (58,000 weights), and the other says
which of the 34 tiles or eight flowers each one is (147,000 weights). `vision.js` runs them on the phone.

The first was trained **only on drawings**, made here in thousands of random styles. The second also learned from 322 tiles
in 21 photos of hands, taken at tables by the project's own players. Those photos aren't published. The drawings:

- shapes and Chinese writing drawn by `faces.py`, with fonts that come with Windows and brush fonts from
  [Google Fonts](https://github.com/google/fonts) under the Open Font License
- flower tiles drawn by `flowers.py`. The seasons are the red flowers and the plants the black ones, with 1 to 4 in the usual
  order: spring, summer, autumn, winter, and plum, orchid, chrysanthemum, bamboo
- [riichi-mahjong-tiles](https://github.com/FluffyStuff/riichi-mahjong-tiles) by FluffyStuff, in the public domain

Other photos were only used to see how well it works and what to draw better, never to train:

| Photos | Tiles | Right |
|---|---|---|
| Single tiles from [mahjong-dataset](https://github.com/Camerash/mahjong-dataset), about 14 sets | 541 | 97% |
| Flowers from there: which one it is | 88 | 76%. 85% are at least taken for a flower |
| Eight photos from Wikimedia Commons (`score.py`) | 130 | 125, and 3 extra |

The 21 photos of hands show two sets of tiles from the same family of designs, laid in rows of two to six, with flowers, a wall
and discards around them. Trained on one of the sets and tested on the tiles of the other, it names all 288 tiles and 22 of
the 23 flowers. With both it reads all 21 photos, but those are photos it has learned from.
Expect somewhat less with sets and light that are new. What goes wrong:

- piles of tiles, and photos from far away or from a low angle
- tiles spread out with gaps, of which some may be taken for a wall or discards
- flowers of sets with other pictures or writing than usual
- blank white dragons, 1 of bamboo, and tiles with English words on them

## Do it again

It needs `torch`, `numpy` and `pillow`, and Node.js for the last step. In an empty folder, unpack riichi-mahjong-tiles into
`fluffy/x`, mahjong-dataset's `train.zip` into `camerash/x`, and put brush fonts into `fonts`. Then run these there:

    python faces.py 2000        # faces.npz
    python train.py 14          # tile.pt
    python flowers.py 2000      # flowers.npz
    python tune.py none 5 tile.pt
    python scenes.py 9000       # scenes.npz
    python find.py 20           # find.pt
    python export.py .../mahjongnet/static/vision.bin
    python photos.py photo.jpg  # what the phone would see

The finder here was trained in two steps: 12 rounds on 7,000 simpler scenes, and then 11 rounds on 9,000 from `scenes.py` as
it is now. The commands above do it in one step, so the result will differ a little.

Drawing uses fonts from `C:/Windows/Fonts`: change `FD` in `faces.py` elsewhere.

`tune.py` goes on training `tile.pt`. With `all` in place of `none` it also uses tiles cut out of photos, from `real/real.npz`:
`X` (n, 128, 96, 3), `Y` (0 to 33 as in `scoring/tiles.py`, 34 to 41 for the flowers, 42 for anything else), `P` (the photo's number) and `K` (its label,
"J" for what isn't a tile).
With drawn flowers alone, 1 to 2% fewer of the other tiles are right.
