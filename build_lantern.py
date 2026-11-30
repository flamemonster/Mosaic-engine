"""Build 'A Lantern for the Drowned', a story-first top-down adventure."""
import os
import sys

from world import World
from objects import Part
from ui_objects import UILabel, UIPanel
from components import TagComponent

PROJECT_NAME = "A Lantern for the Drowned"
OUT_PATH = os.path.join("projects", PROJECT_NAME + ".json")
MAP_W, MAP_H = 1900, 1300

PLAYER_SCRIPT = r'''
SPEED = 205.0
def on_update(dt):
    if game.get("dialogue", False) or game.get("ending", False):
        self.velocity_x = 0.0
        self.velocity_y = 0.0
        return
    dx = (1 if input.key("right") or input.key("d") else 0) - (1 if input.key("left") or input.key("a") else 0)
    dy = (1 if input.key("down") or input.key("s") else 0) - (1 if input.key("up") or input.key("w") else 0)
    mag = math.sqrt(dx * dx + dy * dy)
    if mag > 0:
        dx, dy = dx / mag, dy / mag
    speed = SPEED * (1.55 if input.key("shift") else 1.0)
    self.move_actor(dx * speed * dt, dy * speed * dt)
'''

STORY_SCRIPT = r'''
def on_start():
    game.set("dialogue", False)
    game.set("ending", False)
    game.set("clues", 0)
    game.set("visited", {})
    game.set("opened", False)
    game.set("toast", "The tide is turning. Find the people who remember.")
    game.set("toast_t", 5.0)

def say(speaker, text, choices=None):
    game.set("speaker", speaker)
    game.set("line", text)
    game.set("choices", choices or [])
    game.set("dialogue", True)

def close_dialogue():
    game.set("dialogue", False)
    game.set("choices", [])

def clue(key, title, detail):
    clues = game.get("clue_list", [])
    if key not in clues:
        clues.append(key)
        game.set("clue_list", clues)
        game.set("clues", len(clues))
        game.set("toast", "Memory found: " + title)
        game.set("toast_t", 3.2)
    say(title, detail)

def interact(target):
    ident = target.props.get("story_id", "")
    if ident == "oren":
        if "ledger" not in game.get("clue_list", []):
            say("OREN, THE FERRYMAN", "The water took my house in one night. The lighthouse keeper said the bell would call the tide back. Then she rang it for someone who was already dead.")
        else:
            say("OREN", "I remember the bell now. It rang three times, and your sister was on the rocks before the last note faded.")
    elif ident == "ledger":
        clue("ledger", "THE TIDE LEDGER", "A water-stained ledger lists every name lost in the flood. On the final page: LENA VALE, marked 'heard beneath the bell.' A note in the margin reads: 'A name remembered is a door left open.'")
    elif ident == "ilyan":
        if "bell" not in game.get("clue_list", []):
            say("ILYAN, THE ARCHIVIST", "I have kept the town's records dry for forty years. The old bell was cast from a ship's anchor. It does not summon the dead; it asks the living what they are willing to lose.")
        else:
            say("ILYAN", "The bell's inscription is older than the town: 'Let no one be kept by grief.' I wish I had understood it sooner.")
    elif ident == "bell":
        clue("bell", "THE BELL FRAGMENT", "A silver fragment hums in your hand. You remember Lena laughing on the seawall: 'If the sea ever gives me back, don't let it keep you too.' The note is warm despite the cold.")
    elif ident == "ysra":
        if "letter" not in game.get("clue_list", []):
            say("YSRA, THE LIGHTKEEPER", "I rang the bell. I heard your sister answer from the water, and I let hope make me cruel. I have stood here every night since, afraid to ring it again.")
        else:
            say("YSRA", "You came back with the truth. I can help you choose, but I cannot choose for you. The light is yours tonight.")
    elif ident == "letter":
        clue("LENA'S LETTER", "LENA'S LETTER", "Folded inside the keeper's coat: 'Mara, if you ever find this, remember me alive. Don't turn the whole sea into a grave just to hear my voice again. Go where the morning is.'")
    elif ident == "lighthouse":
        if game.get("clues", 0) < 3:
            say("THE LIGHTHOUSE", "The lamp is dark. You need the ledger, the bell's memory, and Lena's letter before you decide what the light should do.")
        else:
            say("THE LAST LIGHT", "Three memories. One name. The tide waits below, patient as a held breath. What will you ask the light to do?", ["Call Lena home, and let the sea take its due.", "Let Lena go. Keep the living, and face the morning.", "Bind the tide here. No one else will be lost."])

def choose(n):
    if game.get("speaker", "") != "THE LAST LIGHT":
        return
    game.set("ending", True)
    game.set("dialogue", False)
    game.set("ending_choice", n)
    if n == 1:
        game.set("ending_title", "THE RETURNING TIDE")
        game.set("ending_text", "Lena steps from the black water, laughing once more. The sea takes the lighthouse and everyone who chose to stay. You walk inland together, carrying a joy that cost a town.")
    elif n == 2:
        game.set("ending_title", "MORNING, AT LAST")
        game.set("ending_text", "You speak Lena's name, then let the bell fall silent. The water recedes. Ysra opens the door. In the first pale dawn, grief is still there, but it no longer has a voice to command you.")
    else:
        game.set("ending_title", "THE STILLWATER")
        game.set("ending_text", "The lantern burns blue. The tide stops at the seawall, and the town is spared. Each year the water rises a little higher. You stay to tend the light, keeping every name close and every door shut.")

def on_keydown(key):
    if game.get("ending", False):
        if key in ("r", "enter", "space"):
            world.restart()
        return
    if not game.get("dialogue", False):
        if key == "e":
            p = world.find("Player")
            if p is None: return
            best, dist = None, 999999.0
            for obj in world.find_all_by_name("Interact_"):
                dx = obj.center_x - p.center_x
                dy = obj.center_y - p.center_y
                d = dx * dx + dy * dy
                if d < dist and d < 150.0 * 150.0:
                    best, dist = obj, d
            if best is not None: interact(best)
    else:
        choices = game.get("choices", [])
        if choices:
            if key in ("1", "2", "3"):
                choose(int(key))
        elif key in ("e", "space", "return", "enter"):
            close_dialogue()

def on_update(dt):
    if game.get("toast_t", 0.0) > 0:
        game.set("toast_t", max(0.0, game.get("toast_t", 0.0) - dt))
    p = world.find("Player")
    if p is not None:
        best, dist = None, 150.0 * 150.0
        for obj in world.find_all_by_name("Interact_"):
            dx = obj.center_x - p.center_x
            dy = obj.center_y - p.center_y
            d = dx * dx + dy * dy
            if d < dist:
                best, dist = obj, d
        hint = world.find("Prompt")
        if hint is not None:
            hint.visible = best is not None and not game.get("dialogue", False) and not game.get("ending", False)
            if best is not None: hint.text = "E  •  " + best.props.get("prompt", "Look")
    hud = world.find("ClueCount")
    if hud is not None: hud.text = "MEMORIES  %d / 3" % game.get("clues", 0)
    toast = world.find("Toast")
    if toast is not None:
        toast.visible = game.get("toast_t", 0.0) > 0 and not game.get("dialogue", False)
        toast.text = game.get("toast", "")
    panel = world.find("DialoguePanel")
    title = world.find("DialogueSpeaker")
    body = world.find("DialogueText")
    hint = world.find("DialogueHint")
    active = game.get("dialogue", False)
    controls = world.find("Controls")
    if controls is not None: controls.visible = not active and not game.get("ending", False)
    for obj in (panel, title, body, hint):
        if obj is not None: obj.visible = active
    if active:
        title.text = game.get("speaker", "")
        body.text = game.get("line", "")
        choices = game.get("choices", [])
        hint.text = ("1  " + choices[0] + "     2  " + choices[1] + "     3  " + choices[2]) if choices else "E / SPACE  •  Continue"
    ep = world.find("EndingPanel")
    et = world.find("EndingTitle")
    eb = world.find("EndingText")
    eh = world.find("EndingHint")
    ending = game.get("ending", False)
    for obj in (ep, et, eb, eh):
        if obj is not None: obj.visible = ending
    if ending:
        et.text = game.get("ending_title", "")
        eb.text = game.get("ending_text", "")
'''


def part(world, name, x, y, w, h, color, *, shape="rectangle", solid=True,
         z=0, script=None, tags=(), props=None):
    obj = Part(name=name, x=x, y=y, width=w, height=h)
    obj.color, obj.shape = color, shape
    obj.collidable, obj.z_index = solid, z
    if script: obj.script = script
    for i, tag in enumerate(tags[:3]):
        c = TagComponent()
        setattr(c, "tag" if i == 0 else "tag%d" % (i + 1), tag)
        obj.components.add(c)
    for key, value in (props or {}).items():
        obj.props[key] = {"value": value, "type": type(value).__name__, "label": key, "default": value}
    world.objects.append(obj)
    return obj


def label(world, name, x, y, w, h, text, size=18, color=(235, 230, 210), align="left", visible=True):
    obj = UILabel(name=name, x=x, y=y, width=w, height=h)
    obj.text, obj.font_size, obj.text_color, obj.align = text, size, color, align
    obj.visible = visible
    obj.bold = True
    obj.text_shadow = True
    world.objects.append(obj)
    return obj


def panel(world, name, x, y, w, h, color=(13, 20, 29), alpha=228, visible=True):
    obj = UIPanel(name=name, x=x, y=y, width=w, height=h)
    obj.bg_color, obj.alpha = color, alpha
    obj.border_color, obj.border_width = (122, 151, 164), 2
    obj.visible = visible
    world.objects.append(obj)
    return obj


def landmark(world, ident, prompt, x, y, w, h, color, caption):
    part(world, "Interact_" + ident, x, y, w, h, color, shape="circle" if ident in ("bell", "lighthouse") else "rectangle", solid=False, z=6,
         props={"story_id": ident, "prompt": prompt})
    label(world, "Caption_" + ident, x - 42, y - 34, w + 84, 22, caption, 14, (206, 215, 208), "center")


def build_world():
    world = World()
    world.gravity = 0.0
    cam = world.objects[0]
    cam.follow_target, cam.follow_speed = "Player", 7.0
    cam.deadzone_w, cam.deadzone_h = 35, 30
    cam.bounds_enabled, cam.bounds_x, cam.bounds_y = True, 0, 0
    cam.bounds_w, cam.bounds_h, cam.zoom = MAP_W, MAP_H, 0.92

    part(world, "Tideflats", 0, 0, MAP_W, MAP_H, (32, 55, 64), solid=False, z=-100)
    part(world, "TownGreen", 190, 200, 1110, 850, (74, 98, 78), solid=False, z=-99)
    # Sea channel and shore
    part(world, "Sea", 1330, 0, 570, MAP_H, (35, 77, 92), solid=False, z=-98)
    part(world, "Shore", 1280, 0, 48, MAP_H, (151, 137, 101), solid=False, z=-97)
    part(world, "NorthPath", 300, 564, 1030, 74, (119, 111, 83), solid=False, z=-96)
    part(world, "EastPath", 1160, 585, 230, 80, (119, 111, 83), solid=False, z=-96)
    part(world, "SouthPath", 840, 635, 74, 470, (119, 111, 83), solid=False, z=-96)
    # Boundary cliffs / water edges
    for i, (x, y, w, h) in enumerate([(0,0,MAP_W,36),(0,MAP_H-36,MAP_W,36),(0,0,36,MAP_H),(MAP_W-36,0,36,MAP_H),(1325,0,24,460),(1325,720,24,580)], 1):
        part(world, "Boundary%d" % i, x, y, w, h, (47, 58, 60), z=1)
    # Homes, docks, memorial garden, ruined seawall
    for name,x,y,w,h,c in [("FerryHouse",340,335,170,118,(105,79,58)),("Archive",780,300,185,130,(117,96,72)),("KeeperCottage",1070,810,175,120,(98,74,61)),("OldHall",550,820,210,145,(102,89,68))]:
        part(world, name, x, y, w, h, c, z=2)
        part(world, name+"Roof", x-8, y-22, w+16, 34, (71,62,56), z=3)
    for i in range(8):
        part(world, "Grass%d"%i, 230+i*122, 680+(i%3)*78, 24, 40, (106,127,83), shape="circle", solid=False, z=-90)
    for i,(x,y) in enumerate([(250,270),(630,275),(1010,270),(300,1000),(1100,1000),(960,470),(430,760)],1):
        part(world,"Tree%d"%i,x,y,54,72,(48,89,66),shape="circle",solid=False,z=4)
        part(world,"Trunk%d"%i,x+22,y+48,12,28,(91,68,46),z=3)
    for i,(x,y) in enumerate([(1360,532),(1430,510),(1510,536),(1580,514)],1):
        part(world,"Dock%d"%i,x,y,72,22,(117,90,63),z=2)
    part(world,"LighthouseBase",1580,410,150,230,(120,116,103),shape="rectangle",z=2)
    part(world,"LighthouseLantern",1602,365,106,64,(196,171,102),shape="rectangle",z=4)
    part(world,"LanternGlow",1588,348,134,30,(242,205,119),shape="circle",solid=False,z=3)
    part(world,"Seawall",1355,670,490,26,(111,119,113),z=2)

    part(world,"Player",590,590,28,36,(225,204,148),z=7,script=PLAYER_SCRIPT,tags=("player",))
    landmark(world,"oren","Speak with Oren",390,470,34,40,(183,157,112),"OREN")
    landmark(world,"ledger","Read the tide ledger",850,472,38,34,(143,122,81),"TIDE LEDGER")
    landmark(world,"ilyan","Speak with Ilyan",840,420,34,40,(163,177,171),"ILYAN")
    landmark(world,"bell","Touch the bell fragment",1010,970,40,40,(179,190,186),"BELL GARDEN")
    landmark(world,"ysra","Speak with Ysra",1135,890,34,40,(176,147,126),"YSRA")
    landmark(world,"letter","Read Lena's letter",1175,850,34,32,(215,191,146),"KEEPER'S COAT")
    landmark(world,"lighthouse","Approach the lantern",1633,493,44,54,(251,214,134),"THE LAST LIGHT")

    mgr = world.add_world_script(name="StoryDirector")
    mgr.script = STORY_SCRIPT

    panel(world,"HudPanel",14,12,266,78,(12,22,30),196)
    label(world,"GameName",26,19,250,26,"THE DROWNED BELL",19,(232,209,155))
    label(world,"ClueCount",26,48,245,22,"MEMORIES  0 / 3",15,(177,209,201))
    label(world,"Prompt",290,570,440,30,"",18,(255,239,184),"center",False)
    label(world,"Toast",180,100,660,28,"",16,(246,221,160),"center",False)
    label(world,"Controls",18,596,985,22,"WASD / ARROWS move    SHIFT run    E interact    Explore, listen, remember.",14,(182,198,197))

    panel(world,"DialoguePanel",72,424,876,180,(13,20,29),242,False)
    label(world,"DialogueSpeaker",98,444,820,28,"",16,(238,204,133),visible=False)
    label(world,"DialogueText",98,479,820,74,"",18,(234,232,219),visible=False)
    label(world,"DialogueHint",98,565,820,25,"",15,(165,196,197),visible=False)

    panel(world,"EndingPanel",112,116,796,378,(11,18,27),248,False)
    label(world,"EndingTitle",142,148,736,56,"",34,(241,207,137),"center",False)
    label(world,"EndingText",176,226,668,192,"",20,(230,231,218),"center",False)
    label(world,"EndingHint",142,444,736,26,"R / ENTER  •  Begin again",16,(166,195,193),"center",False)
    return world


def main():
    os.makedirs("projects", exist_ok=True)
    world = build_world()
    world.save(OUT_PATH)
    print("Saved project ->", OUT_PATH)
    print("  %d objects, %d world script(s)" % (len(world.objects), len(world.world_scripts)))
    print("Play it: python launcher.py (choose '%s')" % PROJECT_NAME)
    return 0


if __name__ == "__main__":
    sys.exit(main())
