# Art Matrix plugins

Plugins for the [Pimoroni Art Matrix](https://shop.pimoroni.com/products/artmatrix), a 128x128
LED panel. To install them from the board's settings page, add this repository under
**Advanced settings > Plugin Repositories**:

    https://github.com/vwillcox/artmatrix-my-plugins

Then they appear under "Discover more plugins". This repository is built by `build_repo.py`;
edit the projects it builds from, not the folders here.

The Plugin Repositories setting isn't in Pimoroni's own firmware. It comes from my custom
firmware, [vwillcox/artmatrix](https://github.com/vwillcox/artmatrix): Pimoroni's v1.0.0 plus
extra plugin repositories. It installs just like Pimoroni's firmware: drag a `.uf2` from the
[latest release](https://github.com/vwillcox/artmatrix/releases/latest) onto the board. The
firmware-only file keeps your Wi-Fi details, settings and plugins. The
[guide](https://github.com/vwillcox/artmatrix/blob/main/docs/custom-firmware.md) has the details.

## Plugins

- **CheerLights Scenes**: Scenes lit in the CheerLights colour that anyone can set: snow, string lights, fire, fireworks, a lava lamp, a glow, and a Christmas tree, snow globe, street, Earth at night, disco, skyline, stained glass, Ferris wheel, bauble, lighthouse, forest and fountain made in Blender
- **Coast Road**: A road race that drives itself: coast, cliffs and tunnels
- **Coral Reefs**: The world's coral reefs, healthy or bleached, live from NOAA
- **Delve**: A cave digger that plays itself: boulders and gems fall and roll, glowmites burst into gems, hunters chase, crystal moss creeps, with a pilot from beginner to expert
- **Foundry**: A maintenance robot fights through a foundry in 3D
- **Hedge Run**: A hedgehog, a hedge maze and four foxes: a maze chase that plays itself, with a pilot from beginner to expert
- **Last Light**: Lighthouse flares guard a harbour town from falling meteors
- **Mandelbrot**: Dives deep into the Mandelbrot set as its colours flow
- **New Year Countdown**: A neon countdown to New Year over your city's night skyline (40 to choose from), stepping up at 30, 20, 10 and 5 seconds, then fireworks in the last ten CheerLights colours
- **Now Playing Plus**: Spotify as a spinning record, a cassette or glowing art
- **Rail Clock**: The time inside two rings of sweeping rail chevrons
- **Ridgeline**: A wireframe tank battle that plays itself
- **Rock Clock**: A clock kept by a little ship in a vector rock-blasting game: it shoots each minute's digit apart as the minute turns, and fights a saucer for every hour
- **Santa Tracker**: December at the North Pole, then Santa's flight to you
- **Seaside**: A calm sunny shore: waves lap in over golden sand, which glistens wet and slowly dries. A new scene each time
- **Sky March**: Marching machines against a ship that plays itself, with a pilot from beginner to expert
- **Skyguard**: A planet-defence shooter that plays itself: guard the settlers on a glowing alien world from raiders, with a pilot from beginner to expert
- **Stack Clock**: The time built from falling blocks, over a falling-block game that plays itself: a bar dropped as each minute turns clears the rows and rebuilds the digit
- **Star Swarm**: A space shoot-em-up that plays itself, with a pilot from beginner to expert
- **Starlane**: A space trader that plays itself in green wireframe: trading, dogfights, docking and a slowly better ship
- **Video Player**: Plays video clips, and video streamed from your computer
- **Vortex**: A tube shooter that plays itself: sixteen glowing wireframe tubes, with a pilot from beginner to expert
- **Weather Scenes**: The weather outside, as an animated landscape

## Licences

The plugins are under the MIT licence in `LICENSE`. Fonts ship with their own SIL Open Font
Licence files in the plugin folders. Santa Tracker's route (`santa_tracker/route.bin` and
`route.txt`) is cut down from the route in Google's Santa Tracker for Android (`santa.json`),
Copyright 2019 Google LLC, under the Apache License 2.0 in `LICENSE-santa-route`.
CheerLights Scenes' Earth uses NASA's Black Marble 2012 (NASA Earth Observatory with NOAA
NGDC) and Blue Marble Next Generation (Reto Stöckli, NASA Earth Observatory, with topography
and bathymetry by NordNordWest), both in the public domain.
