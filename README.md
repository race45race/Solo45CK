# Solo45CK

Solo mining on your own Umbrel Bitcoin node. The app runs [CKPool](https://github.com/ckolivas/ckpool) **on your Umbrel**, in solo mode, against your node. It does not connect to [solo.ckpool.org](https://solo.ckpool.org) or any other pool. That site is only the public pool that uses the same program.

A block your miner finds is paid to the Bitcoin address in the miner username. The configured donation is **0**. Work and shares stay on your machine. The only thing that leaves Umbrel is a block your own node relays.

CKPool is started with `-B` (solo mode). Stratum is V1 on port **3345**, with version rolling mask `1fffe000` (Braiins OS and Bitaxe). New blocks come from your node's ZMQ hashblock signal, and CKPool falls back to `getblocktemplate` polling if ZMQ is quiet. A found block is submitted by CKPool; it retries while the node is down and keeps `block-<height>-<hash>.hex` under the app data.

Pinned CKPool commit: `e5f81d8dca1185176a1a6ef61c30a608e7633ea3` (GPLv3, Con Kolivas). The only change is that a failed ZMQ connection is retried instead of exiting. New work still comes from your node over `getblocktemplate` while ZMQ is down.

## Try it on Umbrel

1. Wait until the **image** workflow on this repo is green. That publishes `ghcr.io/race45race/solo45ck:<docker/IMAGE_TAG>` for amd64 and arm64.
2. If Umbrel cannot pull the image, open this repo's **Packages**, open `solo45ck`, and set the package visibility to public. The workflow tries to do that itself.
3. On Umbrel: **App Store → Community App Stores → Add**. Paste `https://github.com/race45race/Solo45CK`.
4. Install **Solo45CK**. The Bitcoin app has to be installed. The node has to be synced before shares mean anything.
5. Open the app. Point a miner at:

| | |
|---|---|
| URL | `stratum+tcp://umbrel.local:3345` |
| Username | `yourBitcoinAddress.workerName` |
| Password | `x` |

The address is checked with your node. `bc1…`, `3…` and `1…` all work. The part after the dot is only the worker name.

Port 3345 is used so it does not collide with Solo45 on 3333. Do not move the stratum port above 4000. CKPool treats those ports as high-diff (about difficulty 1,000,000) and a Bitaxe will never land a share. Only point each miner at one of the two apps.

## What the dashboard is reading

CKPool writes one JSON file per address in `logs/users/`. The dashboard reads those local files. It does not fetch them from the internet.

- `hashrate1m`, `hashrate5m`, `hashrate1hr`, `hashrate1d`, `hashrate7d`
- `workers`, `shares`, `bestshare`, `bestever`, `lastshare`
- a `worker` array with the same fields per rig

Pool totals come from `logs/pool/pool.status`. "Round vs network" is CKPool's own percent (accepted share difficulty against network difficulty). It is not a promise you are close to a block.

## Defaults

| Setting | Value | Why |
|---|---|---|
| `mindiff` | 512 | a small Bitaxe can still share |
| `startdiff` | 2048 | S21 vardiff climbs from here |
| `maxdiff` | 0 | no cap |
| `donation` | 0 | you keep the reward |
| `btcsig` | `/Solo45CK/` | coinbase tag |
| job refresh | 15 s | plus an immediate job on a new block |

Change them with the environment entries in `solo45ck-pool/docker-compose.yml` if a rig needs a different floor.

## Build the image yourself

```bash
docker build -f docker/Dockerfile -t solo45ck:local .
```

CKPool's license is GPLv3. This repo does not carry its source; the image clones the pinned commit at build time. The dashboard and Umbrel packaging are MIT.
