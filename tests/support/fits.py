"""Reference fits used by engine and fit operation tests."""
import re

from service.fit import Fit as FitService
from service.port import Port


FITS = {}

FITS['rifter'] = """[Rifter, Golden Rifter]
Damage Control II
Gyrostabilizer II
Small Armor Repairer II
Multispectrum Energized Membrane II

1MN Afterburner II
Warp Disruptor II
Stasis Webifier II

200mm AutoCannon II, Republic Fleet EMP S
200mm AutoCannon II, Republic Fleet EMP S
200mm AutoCannon II, Republic Fleet EMP S

Small Projectile Burst Aerator I
Small Projectile Collision Accelerator I
Small Auxiliary Nano Pump I
"""

FITS['drake'] = """[Drake, Golden Drake]
Ballistic Control System II
Ballistic Control System II
Damage Control II
Reactor Control Unit II

10MN Afterburner II
Large Shield Extender II
Large Shield Extender II
Multispectrum Shield Hardener II
Multispectrum Shield Hardener II
Warp Disruptor II

Heavy Missile Launcher II, Scourge Heavy Missile
Heavy Missile Launcher II, Scourge Heavy Missile
Heavy Missile Launcher II, Scourge Heavy Missile
Heavy Missile Launcher II, Scourge Heavy Missile
Heavy Missile Launcher II, Scourge Heavy Missile
Heavy Missile Launcher II, Scourge Heavy Missile

Medium Core Defense Field Extender I
Medium Core Defense Field Extender I
Medium Core Defense Field Extender I


Hobgoblin II x5
"""

FITS['vexor'] = """[Vexor, Golden Vexor]
Drone Damage Amplifier II
Drone Damage Amplifier II
Damage Control II
Medium Armor Repairer II
1600mm Steel Plates II

10MN Afterburner II
Warp Scrambler II
Stasis Webifier II
Omnidirectional Tracking Link II

Heavy Neutron Blaster II, Void M
Heavy Neutron Blaster II, Void M
Heavy Neutron Blaster II, Void M
Heavy Neutron Blaster II, Void M

Medium Capacitor Control Circuit I
Medium Capacitor Control Circuit I
Medium Capacitor Control Circuit I


Hammerhead II x5
"""

FITS['naglfar'] = """[Naglfar, Golden Naglfar]
Gyrostabilizer II
Gyrostabilizer II
Gyrostabilizer II
Damage Control II
Tracking Enhancer II

Large Shield Extender II
Large Shield Extender II
Sensor Booster II

Hexa 2500mm Repeating Cannon I, Republic Fleet EMP XL
Hexa 2500mm Repeating Cannon I, Republic Fleet EMP XL
Hexa 2500mm Repeating Cannon I, Republic Fleet EMP XL
Siege Module II

Capital Projectile Burst Aerator I
Capital Projectile Collision Accelerator I
Capital Projectile Collision Accelerator I
"""

FITS['astrahus'] = """[Astrahus, Golden Astrahus]
Standup Layered Armor Plating I
Standup Ballistic Control System I
Standup Ballistic Control System I

Standup Focused Warp Disruptor I
Standup Stasis Webifier I

Standup Anticapital Missile Launcher I

Standup Cloning Center I
"""

FITS['proteus'] = """[Proteus, Golden Proteus]
Damage Control II
Medium Armor Repairer II
Magnetic Field Stabilizer II
Magnetic Field Stabilizer II

10MN Afterburner II
Warp Scrambler II
Stasis Webifier II

Heavy Neutron Blaster II, Antimatter Charge M
Heavy Neutron Blaster II, Antimatter Charge M
Heavy Neutron Blaster II, Antimatter Charge M
Heavy Neutron Blaster II, Antimatter Charge M

Medium Hybrid Collision Accelerator I
Medium Hybrid Collision Accelerator I

Proteus Core - Augmented Fusion Reactor
Proteus Defensive - Augmented Plating
Proteus Offensive - Hybrid Encoding Platform
Proteus Propulsion - Localized Injectors
"""

FITS['guardian'] = """[Guardian, Golden Guardian]
Reactor Control Unit II
Reactor Control Unit II
Damage Control II
1600mm Steel Plates II
Medium Armor Repairer II

10MN Afterburner II
Sensor Booster II

Large Remote Armor Repairer II
Large Remote Armor Repairer II
Large Remote Armor Repairer II
Large Remote Armor Repairer II
Large Remote Capacitor Transmitter II
Large Remote Capacitor Transmitter II

Medium Remote Repair Augmentor I
Medium Remote Repair Augmentor I
"""

# Fits which only exist to affect other fits
FITS['bellicose'] = """[Bellicose, Golden Painter]
Target Painter II
Target Painter II
Target Painter II
Stasis Webifier II
Stasis Webifier II
"""

FITS['claymore'] = """[Claymore, Golden Booster]
Shield Command Burst II, Shield Harmonizing Charge
Shield Command Burst II, Shield Harmonizing Charge
"""


def itemLineCount(eft):
    """Amount of items an EFT text should produce (stacked drones count once)"""
    lines = [line.strip() for line in eft.splitlines()[1:]]
    return sum(1 for line in lines if line and not re.match(r'^\[.*\]$', line))


def importFit(key):
    """Import reference fit into saved data, checking that no item was dropped as unknown"""
    eft = FITS[key]
    _, fits = Port.importFitFromBuffer(eft)
    assert len(fits) == 1, 'fit {} failed to import'.format(key)
    fit = fits[0]
    items = [m for m in fit.modules if not m.isEmpty] + list(fit.drones)
    assert len(items) == itemLineCount(eft), 'fit {}: some items were not recognized ({} of {})'.format(
        key, len(items), itemLineCount(eft))
    return FitService.getInstance().getFit(fit.ID)
