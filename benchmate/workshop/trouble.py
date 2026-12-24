"""What usually causes a fault, the likeliest first, and how to find out: prints that warp, motors
that get hot, an ESP32 that restarts. Known at once and without the internet. Like problems.py:
if a word is left that is not understood, somebody else has to answer."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .problems import SMALL

ASKING = """why how what whats what's
fix solve stop prevent avoid cause causes caused reason problem
problems trouble issue issues wrong keep keeps always often sometimes suddenly still again help
tips ways getting get gets got have has having happens happen happening should try check look
seems very so too really much bad badly not isn't doesn't won't don't can't cannot no never
nothing any were about when while during after since into onto off up down out all now anymore
one new cheap some there more less than normal right properly correctly work working works does
did do can could would me rid reduce troubleshoot diagnose repair i'm i've it's there's even
just only every time first second makes make making gives give shows show showing says saying
tells error errors message being been will had""".split()


@dataclass
class Trouble:
    about: str  # what it is about, if that has to be said
    sign: str  # what happens
    words: str  # what else may be said
    lead: str
    steps: tuple[str, ...]
    care: str = ""


PRINT = (r"\b(?:3d )?(?:prints?|printer|printing|printed|part|layers?|filament|nozzle|extruder"
         r"|bed)\b")
PRINTS = ("print prints printer printing printed 3d part parts layer layers filament nozzle "
          "extruder bed plate pla petg abs asa tpu nylon plastic model bambu p1s p1p a1 x1c ender"
          " prusa "
          "small large tall big thin long corner corners edge edges side sides top bottom surface "
          "wall walls lines line between inside")
DRONE = (r"\b(?:drone|quad|quadcopter|fpv|copter|hexacopter|props?|propellers?|escs?|betaflight"
         r"|flight controller|motors?|brushless)\b")
FLYING = ("drone quad quadcopter fpv copter hexacopter prop props propeller propellers esc escs "
          "motor motors brushless flight controller fc betaflight ardupilot flying fly flies hover "
          "hovering takeoff throttle battery lipo frame 5 inch cinewhoop flight flights")
BOARD = r"\b(?:esp ?\d+\w*(?: \w\d)?|arduino|nano|uno|mega|board|nodemcu|pico|microcontroller)\b"
BOARDS = ("esp32 esp8266 esp32s3 esp32c3 esp s3 c3 8266 32 arduino nano uno mega board nodemcu "
          "pico "
          "microcontroller wifi usb code sketch cable computer laptop ide com port serial monitor "
          "module dev kit devkit")

TROUBLES = [
    # 3D printing
    Trouble(PRINT, r"\bstring(?:s|y|ing)?\b|\booz(?:e|es|ing)\b|\bhairs?\b|\bcobwebs?\b",
            PRINTS + " string strings stringy stringing ooze oozes oozing hair hairs cobwebs",
            "Strings are mostly wet filament or a nozzle that is too hot.",
            ("Dry the filament: PLA 4 to 6 hours at 50 °C, PETG 6 hours at 65 °C.",
             "Print 5 to 10 °C cooler.",
             "Raise the retraction a little: up to 1 mm with a direct extruder, 4 to 6 mm with a "
             "tube.", "Move faster between parts, and turn on \"avoid crossing walls\".")),
    Trouble("", r"\bwarp(?:s|ed|ing|age)?\b|\b(?:corners?|edges?|prints?|parts?) (?:\w+ ){0,3}"
            r"(?:lift(?:s|ing)?|curl(?:s|ing)?)\b",
            PRINTS + " warp warps warped warping warpage lift lifts lifting curl curls curling",
            "Corners lift because the plastic shrinks while it cools.",
            ("Wash the plate with dish soap and water, and don't touch it after.",
             "Add a brim of 5 to 8 mm.",
             "Heat the bed more: 60 °C for PLA, 80 °C for PETG, 100 °C for ABS and ASA.",
             "Keep drafts away. ABS, ASA and nylon need a closed printer, with the fan low.",
             "Round the corners that touch the plate.")),
    Trouble("", r"\b(?:not|n't|doesnt|wont|never|stops?|bad|poor|no|fix|improve|better) (?:\w+ "
                r"){0,2}"
            r"(?:stick|sticking|adhere|adhering|adhesion)\b|\b(?:comes?|came|coming|falls?|gets?"
            r"|breaks?) (?:\w+ )?(?:off|loose)(?: (?:from|of))? (?:the |my )?(?:bed|plate)\b"
            r"|\bbed adhesion\b",
            PRINTS + " stick sticking adhere adhering adhesion comes come came coming falls fall "
            "breaks loose doesnt wont poor improve better",
            "The first layer needs a clean plate and the right height.",
            ("Wash the plate with dish soap and water. Fingers leave grease.",
             "Level it again, and lower the nozzle by 0.02 to 0.05 mm until the lines touch.",
             "Print the first layer slowly, 20 to 30 mm/s, and 5 °C hotter, with the fan off.",
             "Use a brim for parts with a small foot.")),
    Trouble(PRINT, r"\blayers? (?:\w+ )?(?:shift(?:s|ed|ing)?)\b|\bshift(?:ed|ing)? layers?\b",
            PRINTS + " shift shifts shifted shifting",
            "The head was held back, or a belt slipped.",
            ("Look whether the nozzle hits curled edges. Slow down, and cool overhangs more.",
             "Tighten the belts until they sound like a low string.",
             "Tighten the small screw of the pulley on each motor shaft.",
             "Lower the acceleration, and feel whether a motor gets very hot.")),
    Trouble(PRINT, r"\b(?:layers? (?:\w+ ){0,2}(?:split(?:s|ting)?|separat(?:e|es|ing)|crack(?:s"
                   r"|ing)?"
            r"|delaminat\w+|bond(?:ing)?)|delaminat\w+|(?:split(?:s|ting)?|crack(?:s|ing)?|breaks?"
            r"|breaking|weak) (?:\w+ ){0,2}(?:between|along|at) (?:the )?layers?|weak layers?)\b",
            PRINTS + " split splits splitting separate separates separating crack cracks cracking "
            "delaminate delaminates delamination delaminating bond bonding breaks breaking weak "
            "along at",
            "The layers do not melt together well enough.",
            ("Print 10 °C hotter.", "Turn the fan down, for ABS and ASA almost off.",
             "Dry the filament.", "Keep the layer below 75% of the nozzle: 0.3 mm for 0.4 mm.",
             "Turn the part, so that the load does not pull the layers apart. Across the layers it "
             "holds only about half.")),
    Trouble(PRINT, r"\bunder[- ]?extru\w+\b|\bgaps?\b|\bnot enough (?:filament|plastic)\b",
            PRINTS + " under extrusion under-extrusion underextrusion extruding under-extruding "
            "underextruded under-extruded gap gaps enough",
            "Too little plastic comes out.",
            ("Look for a half clogged nozzle: push filament through by hand at 10 °C more.",
             "Print slower or hotter. A usual hot end melts 10 to 15 mm³ in a second.",
             "Dry the filament, and look whether the spool turns freely.",
             "Calibrate the flow in the slicer.")),
    Trouble("", r"\b(?:nozzle|extruder|hot ?end)\b.*\b(?:clog(?:s|ged|ging)?|block(?:s|ed)?"
                r"|jam(?:s|med)?"
            r"|click(?:s|ing)?|stuck)\b|\b(?:clogged|blocked|jammed) (?:nozzle|extruder|hot ?end)\b"
            r"|\bno filament (?:\w+ ){0,2}(?:out|extruding)\b|\bfilament (?:\w+ ){0,2}not coming "
            r"out\b"
            r"|\bunclog\b",
            PRINTS + " hotend hot end clog clogs clogged clogging block blocks blocked jam jams "
            "jammed click clicks clicking stuck coming come comes extruding unclog clean",
            "The way for the plastic is blocked, or it is too cold.",
            ("Heat it 20 °C above the usual and push filament through by hand.",
             "Do a cold pull: heat to 220 °C, push some in, cool to 90 °C, and pull it out in one "
             "go. The dirt comes with it.",
             "Check that the fan of the hot end runs, or the plastic softens too high up.",
             "Change the nozzle. Filament with carbon or glass wears brass out in one spool."),
            "The nozzle is over 200 °C hot."),
    Trouble("", r"\belephant'?s? (?:foot|feet)\b|\b(?:first|bottom) layers? (?:\w+ ){0,3}(?:wide"
                r"|wider"
            r"|bulg\w+|squish\w*|flared)\b",
            PRINTS + " elephant elephants elephant's foot feet wide wider bulges bulging squished "
            "squishes flared",
            "The first layers are pressed flat and spread.",
            ("Set \"elephant foot compensation\" to 0.1 to 0.2 mm.",
             "Raise the nozzle by 0.02 mm.", "Cool the bed by 5 °C after the first layer.",
             "Or draw a 0.4 mm chamfer at the bottom edge.")),
    Trouble("", r"\bholes? (?:\w+ ){0,4}(?:too )?(?:small|smaller|tight|undersized?)\b|\bparts? "
                r"(?:\w+ )"
            r"{0,3}(?:not|n't|dont|too tight to) fit\b",
            PRINTS + " hole holes small smaller tight undersize undersized fit fits together dont "
            "come screw screws bolt",
            "Printed holes come out 0.1 to 0.4 mm too small, as the plastic is pulled inwards.",
            ("Draw them larger: 0.2 mm for a hole a screw goes through, 0.1 mm per side for parts "
             "that slide.", "Set \"hole compensation\" (XY) to about 0.1 mm in the slicer.",
             "Drill holes that have to be exact. Print them 0.3 mm too small for that.",
             "Print small upright rings as a test before the whole part.")),
    Trouble(PRINT, r"\bring(?:s|ing)\b|\bghost(?:s|ing)\b|\bripples?\b|\bwav(?:es|y)\b",
            PRINTS + " ring rings ringing ghost ghosts ghosting ripple ripples wave waves wavy "
                     "echo",
            "The printer shakes after sharp corners.",
            ("Lower the acceleration of the outer wall.",
             "Run the vibration calibration (input shaping) again.",
             "Tighten the belts and all screws, and put it on something heavy.")),
    Trouble(PRINT, r"\bspaghetti\b|\b(?:print|prints) (?:\w+ ){0,2}fail(?:s|ed|ing)?\b",
            PRINTS + " spaghetti fail fails failed failing halfway middle mid",
            "Mostly the part came off the plate, or a support fell over.",
            ("Wash the plate and add a brim.",
             "Look at the preview for parts that start in the air, and turn on supports there.",
             "Turn on \"avoid crossing walls\", and slow down for thin, tall parts.",
             "Dry the filament if it also crackles or strings.")),
    Trouble("", r"\bsupports? (?:\w+ ){0,3}(?:hard|difficult|stuck|impossible|fused?)\b|\bremove "
            r"(?:the |my )?supports?\b|\bsupports? (?:\w+ ){0,3}(?:not|n't) come off\b",
            PRINTS + " support supports hard difficult stuck impossible fused fuse remove easier "
            "easily come",
            "The support sits too close to the part.",
            ("Raise the distance above it to one layer, 0.2 mm, or 0.25 mm for PETG.",
             "Use tree supports, and 2 to 3 loose layers between.",
             "Use PLA as support for PETG and the other way round. They do not stick to each "
             "other.", "Turn the part so that it needs none: up to 45° prints freely.")),
    # Drones
    Trouble(DRONE, r"\b(?:motors?|escs?)\b.*\b(?:hot|heat|heats|heating|overheat\w*|burn\w*|warm)\b"
            r"|\b(?:hot|overheating|burning) (?:motors?|escs?)\b",
            FLYING + " hot heat heats heating overheat overheats overheating burn burns burning "
            "burnt warm landing",
            "It works too hard, or it gets a shaky signal.",
            ("If only one is hot: turn it by hand and feel for a rough bearing or a bent shaft, "
             "and "
             "change its propeller.",
             "If all are hot: the propeller is too large or too steep for the KV and the cells. Go "
             "one size down.",
             "After tuning: D is too high, or the filters are too open. Go back to the standard "
             "values.",
             "Look for too much weight. It should hover below half throttle."),
            "Too hot to hold for 3 seconds is about 60 °C or more. Above 80 °C the magnets and the "
            "windings suffer."),
    Trouble(DRONE, r"\bflips?\b|\bflipping\b|\bflipped\b|\bturns? over\b|\btips? over\b",
            FLYING + " flip flips flipping flipped turns turn over tips tip start take",
            "Something does not match what the flight controller thinks.",
            ("Check that each propeller is the right way: the higher edge goes first.",
             "Check the turning direction and the order of the motors in the Motors tab.",
             "Check the arrow of the flight controller, or set its turn in the software.",
             "Check that all motors start together."),
            "Take the propellers off for these checks."),
    Trouble(DRONE, r"\bdrift(?:s|ing|ed)?\b|\bpulls? (?:to|towards)\b",
            FLYING + " drift drifts drifting drifted pull pulls left right towards side one stay",
            "Without GPS every drone drifts a little. If it always goes the same way:",
            ("Calibrate the accelerometer on a level table.",
             "Trim it, and look whether the sticks are centred at 1500 in the Receiver tab.",
             "Move the battery until it balances in the middle.",
             "Look for a bent propeller, shaft or arm.")),
    Trouble(DRONE + r"|\bjello\b", r"\bjello\b|\bvibrat\w+\b|\boscillat\w+\b"
                                              r"|\bshak(?:e|es|"
            r"ing|y)\b|\bwobbl\w+\b",
            FLYING + " jello vibrate vibrates vibration vibrations vibrating oscillate oscillates "
            "oscillation oscillations oscillating shake shakes shaking shaky wobble wobbles "
            "wobbling "
            "video camera footage air",
            "Look for the mechanical cause before you change the tuning.",
            ("Put on new propellers. A small nick is enough.",
             "Spin the motors one by one without propellers and feel for the rough one.",
             "Tighten the arms and the motor screws, and check for cracks.",
             "Mount the flight controller and the camera on soft rubber.",
             "Fast shaking when you push the throttle: lower P and D by 10 to 20%.")),
    Trouble(DRONE, r"\b(?:motors?|escs?)\b.*\b(?:twitch\w*|stutter\w*|jerk\w*|not (?:spin\w*"
                   r"|turn\w*"
            r"|start\w*|run\w*)|(?:doesn't|won't|don't|doesnt|wont|dont) (?:\w+ )?(?:spin|turn"
            r"|start"
            r"|run))\b",
            FLYING + " twitch twitches twitching stutter stutters stuttering jerk jerks jerking "
            "spin spins spinning turn turns turning start starts starting run running doesnt wont "
            "dont",
            "Mostly one of the three motor wires has no contact.",
            ("Check the three solder joints of the motor, and measure between them: all three "
             "pairs show the same low resistance.",
             "Swap this motor to another ESC. If the fault moves with it, it is the motor.",
             "Look for a screw that is too long and touches the winding.",
             "Set the same protocol in the ESC and the controller, such as DShot300."),
            "Take the propellers off first."),
    Trouble("", r"\b(?:not|n't|doesnt|wont|dont|refuses to) arm(?:ing)?\b",
            FLYING + " arm arming armed doesnt wont dont refuses beeps beep beeping",
            "Betaflight tells the reason: type \"status\" in its CLI and read the arming flags.",
            ("THROTTLE: the stick is not at the bottom, or its lowest value is above 1050.",
             "ANGLE: it does not stand level. Calibrate the accelerometer.",
             "RXLOSS: the receiver gets no signal. Bind it again.",
             "MSP: the configurator is still connected. Unplug the USB cable."),
            "Take the propellers off for these checks."),
    Trouble(DRONE + r"|\bflight time", r"\bflight times?\b.*\b(?:short|low|less|bad|poor)\b"
            r"|\b(?:short|low|poor"
                   r"|increase"
            r"|improve|more|longer) (?:\w+ )?flight times?\b|\bfl(?:y|ies) (?:\w+ ){0,3}(?:short"
            r"|longer)"
            r"\b", FLYING + " time times short low less poor increase improve longer minutes",
            "Weight and the propeller decide it.",
            ("Take off what is not needed. 10% less weight flies about 15% longer.",
             "Use larger propellers with a lower KV, as large as the frame takes.",
             "Check the battery: with age its inner resistance rises and it sags early.",
             "A larger battery helps until it weighs as much as all the rest. Above that it gains "
             "little."),
            "Say \"flight time\" with the weight and the battery, and I work it out."),
    Trouble("", r"\bcalibrat\w+ (?:\w+ ){0,3}escs?\b|\besc calibration\b",
            FLYING + " calibrate calibrating calibration calibrated range signal pwm",
            "It teaches each ESC where zero and full throttle are.",
            ("Take the propellers off.",
             "With the battery unplugged, set the throttle to full, 2000 µs.",
             "Plug the battery in and wait for the two beeps.",
             "Set the throttle to zero, 1000 µs, and wait for the long beep. Done."),
            "With DShot there is nothing to calibrate. In Betaflight the Motors tab does this with "
            "the master slider."),
    # Electronics
    Trouble(BOARD + r"|\bbrown ?out\b", r"\bbrown ?out\b|\b(?:restart|reset|reboot)(?:s|ed|ing|ting"
            r"|ting itself)?\b|\bboot ?loop(?:s|ing)?\b|\bcrash(?:es|ed|ing)?\b",
            BOARDS + " brownout brown out detector triggered was restart restarts restarted "
            "restarting reset resets resetting reboot reboots rebooting bootloop boot loop loops "
            "crash crashes crashed crashing itself motor servo relay turns starts connects "
            "connecting random randomly",
            "The first line in the serial monitor says which of these it is.",
            ("\"Brownout\": the supply dips. Use a short, thick USB cable or a supply for 1 A, and "
             "put 470 µF next to the board. Feed motors and servos separately, with the grounds "
             "joined.",
             "\"Guru Meditation\": a mistake in the code, mostly an array read past its end or a "
             "pointer to nothing.",
             "\"Watchdog\": a loop runs too long without a delay(1) or yield().",
             "\"Stack\": a task needs more stack, or a large array belongs outside the function.")),
    Trouble(BOARD + r"|\bupload\b|\bavrdude\b|\bstk500", r"\bwrong boot mode\b|\bfailed to"
            r" connect\b|\bnot in sync\b"
            r"|\bstk500\w*\b|\b(?:upload|flash)(?:s|ing)? (?:\w+ ){0,2}(?:fail\w*|not work\w*"
            r"|error)\b"
            r"|\b(?:can't|cannot|won't|not) (?:upload|flash|program)\b|\b(?:can't|cannot|won't) "
            r"(?:\w+ )?upload\b",
            BOARDS + " wrong boot mode failed connect sync stk500 upload uploading uploads fail "
            "fails failed failing flash flashing program detected programmer responding timed"
            " avrdude resp getsync attempt "
            "waiting packet header",
            "The board does not listen when the upload starts.",
            ("Close every serial monitor. Only one program can use the port.",
             "ESP32: hold the BOOT button until \"Connecting\" is over.",
             "Choose the right board and port. Many cheap Nanos need \"ATmega328P (Old "
             "Bootloader)\".",
             "Take wires off pins 0 and 1 on an Arduino, and off 0, 2, 12 and 15 on an ESP32.",
             "Try another cable. Some only charge.")),
    Trouble(BOARD, r"\b(?:not (?:\w+ )?(?:recogni[sz]ed?|show|appear|connect|find|see|detected"
            r"|found|showing|visible|listed"
            r"|connecting)|(?:doesn't|won't|does not|isn't) (?:\w+ )?(?:show|appear|connect|"
            r"recogni[sz]ed|detected|showing)|no (?:com )?port|(?:can't|cannot) (?:find|see))\b",
            BOARDS + " recognized recognised detected found showing visible listed connecting "
            "connect appear recognize recognise find see windows device manager driver",
            "Windows does not see its USB chip.",
            ("Try another cable first. Many only charge and have no data wires.",
             "Look at the chip next to the socket and install its driver: CH340 or CP2102.",
             "Plug it straight into the laptop, not into a hub.",
             "Look in Device Manager under Ports while you plug it in. If nothing changes with two "
             "cables, the board or its socket is broken.")),
    Trouble("", r"\bserial (?:monitor|output|port)?\b.*\b(?:garbage|gibberish|strange|weird|random|"
            r"rubbish|question marks|symbols|characters)\b|\b(?:garbage|gibberish|strange|weird) "
            r"(?:\w+ ){0,3}serial\b",
            BOARDS + " output garbage gibberish strange weird random rubbish question marks "
                     "symbols "
            "characters prints printing",
            "The speed does not match.",
            ("Set the monitor to the number in Serial.begin(), mostly 115200 or 9600.",
             "A few strange letters at the start are normal on an ESP: it boots at 74880 (ESP8266) "
             "or prints its own start messages.",
             "If it stays, look for a loose ground wire, or the wrong crystal chosen for the "
             "board.")),
    Trouble(r"\bi2c\b|\bsensor\b|\boled\b|\bdisplay\b|\bmpu ?\d+\b|\bbm[ep] ?\d+\b",
            r"\b(?:not|n't|no) (?:\w+ ){0,2}(?:found|detected|working|work|respond\w*|answer\w*"
            r"|devices?"
            r"|show\w*|find|see)\b",
            BOARDS + " i2c sensor oled display mpu6050 mpu bme280 bmp280 bmp180 bme bmp 280 6050 "
                     "180 "
            "ssd1306 address found detected respond responding answer answering device devices "
            "scanner screen lcd find see blank black",
            "Check these in order. The first is the most common.",
            ("SDA and SCL swapped, or no common ground. ESP32: SDA 21, SCL 22. Uno: A4 and A5.",
             "Run an I2C scanner. If it shows another address, use that: 0x76 or 0x77, 0x3C or "
             "0x3D, 0x68 or 0x69.",
             "Nothing found: add 4.7 kΩ from SDA and from SCL to 3.3 V, and shorten the wires.",
             "Check the voltage. A 3.3 V sensor on 5 V may be dead already.")),
    Trouble(r"\b(?:regulator|ams1117|lm7805|7805|ldo|1117)\b", r"\b(?:hot|heat|heats|heating"
                                                               r"|overheat"
            r"\w*|burn\w*)\b",
            BOARDS + " regulator voltage ams1117 lm7805 7805 ldo 1117 linear hot heat heats "
                     "heating "
            "overheat overheats overheating burn burns burning",
            "A linear regulator turns the voltage it takes away into heat: volts in minus volts "
            "out, times the current.",
            ("Work it out: 12 V to 5 V at 0.5 A is 3.5 W. Without a heat sink about 1 W is the "
             "most.", "Feed it with less voltage, 1.5 to 2 V above what comes out.",
             "Use a small switching converter (buck) instead. It stays cool.",
             "If it is hot without a load, look for a short or a part that is turned round.")),
    Trouble(r"\bservos?\b", r"\b(?:jitter\w*|shak(?:e|es|ing)|twitch\w*|vibrat\w*|buzz\w*|humm\w*"
            r"|jump\w*)\b",
            BOARDS + " servo servos jitter jitters jittering jittery shake shakes shaking twitch "
            "twitches twitching vibrate vibrates vibrating buzz buzzes buzzing hum humming jump "
            "jumps jumping sg90 mg90s mg996r",
            "Mostly the supply is too weak.",
            ("Give it its own 5 V supply, 1 A for a small and 2.5 A for a large servo, and join "
             "the "
             "grounds.", "Put 470 µF across its supply, close to the servo.",
             "Write only when the value changes, and smooth a noisy potentiometer.",
             "If it buzzes while standing still, it is holding against a load or its stop.")),
    Trouble(r"\b(?:lipo|li-?po|battery|batteries|cell|li-?ion|pack)\b", r"\b(?:swollen|swelling"
                                                                        r"|swell"
            r"|swells|puff(?:y|ed|ing)?|bloated|expanded|bulging|punctured|dented)\b",
            FLYING + " lipo li-po batteries cell cells li-ion pack swollen swelling swell swells "
            "puffy puffed puffing bloated expanded bulging punctured dented use safe charge "
            "dispose",
            "Don't charge it and don't fly it any more. Gas inside means that it is damaged, and "
            "it "
            "can catch fire.",
            ("Put it outside, on stone or in a metal box with sand, away from anything that burns.",
             "Tape its contacts and take it to a collection point for batteries. Tell them that it "
             "is damaged.",
             "It comes from emptying below 3.3 V per cell, storing it full, or too much current. "
             "Store at 3.8 V per cell."),
            "Never press or pierce it. If you are unsure, ask somebody who knows LiPo batteries "
            "well."),
    Trouble(r"\bsolder(?:ing)?\b", r"\b(?:not|n't|doesnt|wont) (?:stick\w*|flow\w*|melt\w*|take)\b"
            r"|\bcold joints?\b|\bballs? up\b|\bbad joints?\b",
            "solder soldering iron joint joints cold ball balls up stick sticks sticking flow "
            "flowing melt melting take doesnt wont pad pads wire wires tip",
            "The metal is too cold or not clean.",
            ("Heat the pad and the wire together, then touch the solder to them, not to the iron.",
             "Use flux. It is what lets solder flow.",
             "Clean the tip on wet sponge and keep a little solder on it.",
             "Set 330 to 350 °C for solder with lead, 370 °C without. Use a wide tip for ground "
             "areas.")),
    Trouble(r"\bl298n?\b|\bmotor driver\b", r"\b(?:hot|heat\w*|weak|slow|not enough|low)\b",
            BOARDS + " l298n l298 motor motors driver drivers hot heat heats heating weak slow "
            "enough low voltage power turn turns",
            "The L298N is an old design. It keeps 2 V and more for itself and turns that into "
            "heat.",
            ("Give it 2 V more than the motor needs.",
             "Check the current when the motor is held: over 2 A is too much for it.",
             "Use a modern driver instead: DRV8833 up to 1.5 A, TB6612 up to 1.2 A, BTS7960 for "
             "large motors.")),
    # Mechanics
    Trouble(r"\b(?:screws?|bolts?|nuts?)\b", r"\b(?:loose|loosen\w*|undone|unscrew\w*|vibrate out"
            r"|come out|fall out|falling out)\b",
            "screw screws bolt bolts nut nuts loose loosen loosens loosening undone unscrew "
            "unscrews "
            "come comes coming vibrate vibration vibrations fall falls falling drone motor frame "
            "m2 "
            "m2.5 m3 m4 m5 m6 m8",
            "They were not tight enough for the load, or vibration turns them.",
            ("Tighten them to the right torque. Ask me: \"torque for M3\".",
             "Put a drop of medium (blue) thread locker on metal in metal. Not on plastic: it "
             "cracks ABS and polycarbonate.", "Use nuts with a nylon ring where there is room.",
             "In plastic use heat-set inserts and a washer, as plastic gives way with time.")),
    Trouble(r"\b(?:tap|taps|tapping|drill|drills|end ?mill|cutter|bit)\b", r"\b(?:break(?:s"
                                                                           r"|ing)?|broke"
            r"|broken|snap(?:s|ped|ping)?|chatter\w*|burn\w*)\b",
            "tap taps tapping drill drills drilling endmill end mill mills milling cutter bit bits "
            "break breaks breaking broke broken snap snaps snapped snapping chatter chatters "
            "chattering burn burns burning cnc aluminium aluminum steel hole holes in stainless",
            "Too much load, or the chips can't get out.",
            ("Drill the right hole first. Ask me: \"tap drill for M5\".",
             "Use cutting oil, and turn a hand tap half a turn back after each turn.",
             "Clamp the part firmly, and let the tool stick out as little as possible.",
             "For chatter: less depth, a slower spindle and a steady feed. Rubbing dulls it.")),
]


def _left(text: str) -> set[str]:
    """The words, without numbers and their units, which do not change a usual cause."""
    text = re.sub(r"\bm\d+(?:\.\d)?\b", " ", text)  # M3
    text = re.sub(r"(?<![a-z\d])\d[\d.,]*(?: ?(?:mm|cm|inch(?:es)?|v|volts?|mah|kv|a|amps?|s|g"
                  r"|grams?|%"
                  r"|°c|degrees|minutes?|min|hours?))?(?![a-z\d])", " ", text)
    return {w.strip("'-").removesuffix("'s") for w in re.findall(r"[^\s,?!;:().\"/]+", text)} - {""}


KNOWN = SMALL | set(ASKING)
CAUSES = [(t, KNOWN | set(t.words.split())) for t in TROUBLES]
BASIS = "the usual causes, the likeliest first. Nothing was measured on yours"


def answer(text: str) -> str | None:
    """The usual causes, or None if this is about something else."""
    said = text.lower().replace("\u2019", "'")
    said = re.sub(r"\bwon'?t\b", "will not", re.sub(r"\b(?:can'?t|cannot)\b", "can not", said))
    said = re.sub(r"\b(do|does|did|is|are|was|were|has|have|had|could|would|should)n'?t\b", r"\1"
            r" not",
                  said)
    if len(said) > 200 or re.match(r"(?:is|are) (?:my|the)\b", said):  # only it can tell
        return None
    left = _left(said)
    for t, known in CAUSES:
        if left <= known and re.search(t.sign, said) and re.search(t.about, said):
            steps = "\n".join(f"{n}. {step}" for n, step in enumerate(t.steps, 1))
            return "\n".join(filter(None, (t.lead, steps, t.care)))
    return None
