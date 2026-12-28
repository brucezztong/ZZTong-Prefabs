# StampMaker

Makes terrain stamps for 7 Days to Die's random world generator: rivers, lakes,
canyons, craters, plains, hills and mountains.

## What you need
- Windows and Python 3 from [python.org](https://www.python.org/downloads/).
  Leave "tcl/tk and IDLE" ticked when installing: that is the window toolkit.
- Two packages. In PowerShell or a Command Prompt:

      py -m pip install numpy pillow

- An internet connection for rivers, lakes and canyons, which use real map data.
- 7 Days to Die, to use the stamps.

## Running it
Unzip, then double-click `StampMaker.pyw`. If nothing happens, run it from a
Command Prompt in the `StampMaker` folder to see the error:

    py StampMaker.pyw

## Where stamps go
They are saved to a `Stamps` folder **beside** the `StampMaker` folder. The game
reads stamps from the `Stamps` folder of a mod, so put both inside a mod:

    7DaysToDie\Mods\MyStamps\
        ModInfo.xml
        Stamps\
        StampMaker\

You can choose another folder under **Options**. There you can also set your own
file name prefix (it starts as `custom`) and the game's install folder, if it is
not in the usual Steam location.

A new world has to be generated to see new or changed stamps.

## Good to know
- The **Credits** button lists the map and elevation data sources.
- Copies of the game's own stamps belong to its makers. Do not share them.
