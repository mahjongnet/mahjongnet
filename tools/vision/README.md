# How MahjongNet learned to read tiles

`mahjongnet/static/vision.bin` has two small networks. One finds the tiles in a photo (58,000 weights), and the other says
which of the 34 tiles each one is (141,000 weights). `vision.js` runs them on the phone.

They were trained **only on drawings**, made here in thousands of random styles, so no photo's licence applies to them:

- shapes and Chinese writing drawn by `faces.py`, with fonts that come with Windows and brush fonts from
  [Google Fonts](https://github.com/google/fonts) under the Open Font License
- [riichi-mahjong-tiles](https://github.com/FluffyStuff/riichi-mahjong-tiles) by FluffyStuff, in the public domain

Real photos were only used to see how well it works and what to draw better, never to train:

| Photos | Tiles | Right |
|---|---|---|
| Single tiles from [mahjong-dataset](https://github.com/Camerash/mahjong-dataset), about 14 sets | 541 | 98% |
| Eight photos from Wikimedia Commons, showing just the tiles (`score.py`) | 130 | 126, and 1 extra |

| Two more from there, close-ups of every tile in neat rows, not looked at until the end | 68 | 67 |

The first two rows' photos also showed what to improve, so expect somewhat less with sets and light that are new. No photo
of a hand taken by a player at a table has been tried yet. What goes wrong:

- tiles that are turned sideways or upside down, piles of tiles, and photos from far away or from a low angle
- flowers, which are sometimes read as another tile, most often 1 of bamboo
- blank white dragons, 1 of bamboo, and tiles with English words on them

## Do it again

It needs `torch`, `numpy` and `pillow`, and Node.js for the last step. In an empty folder, unpack riichi-mahjong-tiles into
`fluffy/x`, mahjong-dataset's `train.zip` into `camerash/x`, and put brush fonts into `fonts`. Then run these there:

    python faces.py 2000        # faces.npz
    python train.py 14          # tile.pt
    python scenes.py 9000       # scenes.npz
    python find.py 20           # find.pt
    python export.py .../mahjongnet/static/vision.bin
    python photos.py photo.jpg  # what the phone would see

The finder here was trained in two steps: 12 rounds on 7,000 simpler scenes, and then 11 rounds on 9,000 from `scenes.py` as
it is now. The commands above do it in one step, so the result will differ a little.

Drawing uses fonts from `C:/Windows/Fonts`: change `FD` in `faces.py` elsewhere.
