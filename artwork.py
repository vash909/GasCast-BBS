"""Original ANSI line art for black-background, monospaced terminals."""


# Set both colours on every pen change. This lets adjacent areas share a
# boundary without leaking their background into the rest of the line.
def pen(fg, bg=40):
    return f"\x1b[{fg};{bg}m"


INK = "\x1b[0;37;40m"
WHITE = pen(97)
AMBER = pen(93)
OCHRE = pen(33)
GREY = pen(90)

# Keep dark grey for decorative shading. Text uses black on light fills,
# or light grey, white and yellow on black.
LABEL = pen(30, 47)
GOLD = pen(30, 103)
PANEL = pen(97, 100)
SHADE = pen(37, 100)
SNOW = pen(97, 47)
BRASS = pen(30, 43)
PALETTE = {
    "i": WHITE,
    "t": INK,
    "a": AMBER,
    "o": OCHRE,
    "b": GREY,
    "w": WHITE,
    "g": AMBER,
    "sea": PANEL,
    "shade": SHADE,
    "sky": LABEL,
    "case": LABEL,
    "gold": GOLD,
    "paper": LABEL,
    "dial": AMBER,
    "hot": BRASS,
    "sun": GOLD,
    "lcd": AMBER,
    "signal": GOLD,
    "steel": PANEL,
    "red": BRASS,
    "cloud": SNOW,
}

# Five-row sign lettering. The additional column on the right is a shadow.
GLYPHS = {
    "O": (" ### ", "## ##", "## ##", "## ##", " ### "),
    "Z": ("#####", "   ##", "  ## ", " ##  ", "#####"),
    "8": (" ### ", "## ##", " ### ", "## ##", " ### "),
    "0": (" ### ", "## ##", "#####", "## ##", " ### "),
    "A": (" ### ", "## ##", "#####", "## ##", "## ##"),
    "B": ("#### ", "## ##", "#### ", "## ##", "#### "),
    "C": (" ####", "##   ", "##   ", "##   ", " ####"),
    "D": ("#### ", "## ##", "## ##", "## ##", "#### "),
    "E": ("#####", "##   ", "#### ", "##   ", "#####"),
    "F": ("#####", "##   ", "#### ", "##   ", "##   "),
    "G": (" ####", "##   ", "## ##", "## ##", " ####"),
    "H": ("## ##", "## ##", "#####", "## ##", "## ##"),
    "I": ("###", " # ", " # ", " # ", "###"),
    "K": ("## ##", "#### ", "###  ", "#### ", "## ##"),
    "L": ("##   ", "##   ", "##   ", "##   ", "#####"),
    "M": ("## ##", "#####", "# # #", "#   #", "#   #"),
    "N": ("#  ##", "## ##", "#####", "## ##", "##  #"),
    "P": ("#### ", "## ##", "#### ", "##   ", "##   "),
    "R": ("#### ", "## ##", "#### ", "## ##", "## ##"),
    "S": (" ####", "##   ", " ### ", "   ##", "#### "),
    "T": ("#####", " ### ", "  #  ", "  #  ", "  #  "),
    "U": ("## ##", "## ##", "## ##", "## ##", " ### "),
    "V": ("## ##", "## ##", "## ##", " # # ", "  #  "),
    "W": ("#   #", "# # #", "# # #", "#####", " # # "),
    "X": ("## ##", " # # ", "  #  ", " # # ", "## ##"),
}

SIGN_NAMES = {
    "SOTA": "SOTA",
    "POTA": "POTA",
    "BBS Directory": "BBS",
    "The Wall": "WALL",
    "One Liners": "LINE",
    "Retro": "Z80",
    "Mail": "MAIL",
    "Members": "CREW",
    "News": "NEWS",
    "Sked Board": "SKED",
    "Space Weather": "SUN",
    "CVE Board": "CVE",
    "DX Cluster": "DX",
    "Reverse Beacon Network": "RBN",
    "HF Propagation": "HF",
    "APRS": "APRS",
}


def lettering(name):
    """Render a chromed sign with ASCII highlights and a one-cell extrusion."""
    glyphs = [GLYPHS[ch] for ch in name]
    rows = [" ".join(parts) for parts in zip(*glyphs)]
    tones = (SNOW, LABEL, GOLD, pen(93, 43), BRASS)
    result = []
    for y, row in enumerate(rows):
        line = []
        for x, ch in enumerate(row + " "):
            if ch == "#":
                line.append(("~  =#"[y], tones[y]))
            elif x and row[x - 1] == "#":
                line.append((":" if y < 3 else ".", GREY))
            else:
                line.append((" ", INK))
        result.append(line)
    return result


def render_cells(cells):
    line = []
    active = None
    for char, colour in cells:
        if active != colour:
            line.append(colour)
            active = colour
        line.append(char)
    return "".join(line) + INK


LOGO = "\n".join(render_cells(row) for row in lettering("GASCAST"))


# A small front panel occupies the free space under station details.
RECEIVER = r"""
{sky}.----------------------------------------------.
{case}| {gold}VFO A{case}  {lcd} 14.074 MHz  {case}   {steel} .---. {case}    {sea}|||||||||{case}  |
{case}| {dial}S 1 3 5 7 9 +20 +40{case}    {steel}(  o  ){case}    {sea}|||||||||{case}  |
{sea}| {signal}========{sun}===={hot}=={shade}......{sea}    {steel}'---'{sea}     {dial}o  o  o  {sea}  |
{shade}'----------------------------------------------'
"""


# Each pair is a complete instrument or scene and its wide-screen companion.
SCENES = {
    "SOTA": (
        r"""
                  {a}|{gold} SOTA {a}
                  {w}|
       {w}/\        {sky}/\{w}          /\
      {sky}/  \{w}      {paper}/  \{w}        {sky}/  \
  {sea}___/ /\ \____/ /\ \______/{shade}____\__
{shade} /___/  \_____/ /  \ \____/  /\  \_\
""",
        r"""
   {a}|       {sky}.------------.
   {a}| {case}_____{case}| {lcd}  7032 kHz {case}|
  {sea}[#]{case}     |------------|
  {sea}|O|{case}     | {gold}CW{case}   ( o ) |
  {sea}'-'{shade}     '------------'
""",
    ),
    "POTA": (
        r"""
       {a}|           {w}/\       {a}.{gold}---{a}.
      {i}-+-   {w}/\    {sea}/  \{w}     {gold}(   )
       {i}|   {sea}/  \  /____\      {o}'-'
      {steel}/X\ {sea}/____\ /    \{t}   /\
     {sea}/_X_\ {t} ||  {sea}/______\ {t}/__\
 {shade}____|___|__||_____| |___|[]|__
""",
        r"""
  {a}*  {w}.--------------.
  {a}|  {case}| {gold} PARKS ON AIR {case}|
  {a}|  {sea}|______________|
  {a}|       {w}||  ||
{shade}__|_______||__||______
""",
    ),
    "Retro": (
        r"""
 {sky}.-----------------.  {case}.--------.
 {case}| {shade} .------------. {case}|  | {sea}====== {case}|
 {case}| {shade} |{lcd} A>DIR      {shade}| {case}|  | {gold} A:   {case}|
 {case}| {shade} |{lcd} BBCBASIC   {shade}| {case}|  | {sea}====== {case}|
 {case}| {shade} '------------' {case}|  | {gold} B:   {case}|
 {sea}'------{gold} Z80 {sea}------'  {sea}'--------'
""",
        r"""
    {case}.----------------.
   {paper}/ [][] [][] [][] /
  {paper}/ [][][][][][][] /
 {paper}/ [] [_______] []/
{sea}'----------------'
""",
    ),
    "BBS Directory": (
        r"""
 {a}.--.                 .--.
 {gold}|01|{a}-----{case}[ MODEM ]{a}----{gold}|02|
 {o}'--'         {w}|        {o}'--'
     {w}.-------+-------.
  {case}[ BBS ]  {gold}[ BBS ]  {case}[ BBS ]
""",
        r"""
   {sky}.---------------------.
   {case}| {gold}RX{case} {lcd}o{case}  {gold}TX{case} {lcd}o{case}  {gold}DCD{case} {lcd}o{case}   |
   {sea}|---------------------|
   {shade}'---------------------'
""",
    ),
    "The Wall": (
        r"""
{shade}.___||________||____||_____.
{case}|_____|{gold}  73 DE GASCAST {case}|___|
{shade}|__|_______|______|________|
{case}|_____|_______|_______|____|
{shade}'__|_______|______|________'
""",
        r"""
       {a}/|
      {gold}/ /
     {gold}/ /
    {paper}/_/
 {o}..{w}/
""",
    ),
    "One Liners": (
        r"""
 {gold}.------------------------.
 {gold}| {case} CQ CQ CQ ... 73!      {gold}|
 {gold}'------.   .-------------'
         {a}\ /
          {o}V
""",
        r"""
   {case}.----------------.
   {case}| {lcd} > HELLO!      {case}|
   {sea}'----------------'
      {shade}'----------'
""",
    ),
    "Space Weather": (
        r"""
{a}     \   |   /        {b}.   *    .        {t}.-.
{a}   .{sun}--~~~~~~~--{a}.        {i}.  +  .      {t}.-'   '-.
  {a}/{sun}  :  o  ::.  {a}\   {o}.   :   .     {t}.-'   {i}.-.   {t}'-.
 {a}/{gold} o   .-^-._ :: {a}\    {a}---> --->   {t}/    {sea}/ {signal}# {sea}\{t}    \
{a}({gold}::. / {hot}*{gold}  \  ~.   {a})  {sun} > {a} > {sun} > {t}    (    {sea}|{signal} o {sea}|{t}    )
 {o}\{hot} .: ~.__/  ::. {o}/    {a}---> --->   {t}\    {sea}\ {signal}# {sea}/{t}    /
  {o}\{hot}  ::.  o ..  {o}/   {o}'   :   '     {t}'-.   {i}'-'   {t}.-'
   {o}'{red}--._____.--{o}'        {i}'  +  '      {t}'-.   .-'
{o}     /   |   \       {i}SOLAR WIND         {t}'-'
""",
        r"""
   {sky}.------------------------.
   {case}| {gold}WWV   {case}GEOPHYSICAL DESK |
   {sea}|------------------------|
   {shade}| . . . . . . . . . . .  |
   {lcd}| ___/\_    /\   _/\___  |
   {lcd}|       \__/  \_/        |
   {steel}| UT   00   06   12   18 |
   {case}'------------------------'
""",
    ),
    "Sked Board": (
        r"""
    {a}|                 {a}|
  {i}--+--    {gold}CQ SKED{i}  --+--
   {steel}/X\{t}   {i}  >>> <<<   {steel}/X\
  {sea}/_X_\{t}             {sea}/_X_\
{shade}~~~~~{sea}~~~{shade}~~~{sea}~~~~~~~{shade}~~~{sea}~~~~~~
""",
        r"""
{sky}.----{paper}[]{sky}------{paper}[]{sky}----.
{case}| {gold}UTC {case}  FIELD  LOG |
{sea}|------------------|
{paper}| {red}[]{paper} ____  ______  |
{sky}'------------------'
""",
    ),
    "CVE Board": (
        r"""
 {sky}.-----------------------.
 {case}| UNIX SECURITY BULLETIN|
 {sea}|-----------------------|
 {steel}| {hot}CVE{steel}  ####  -  #####   |
 {shade}'-----------------------'
""",
        r"""
     {sun}.----------.
     {gold}|  {red}[ ! ]{gold}   |
      {hot}\   NVD  /
       {red}'-.__.-'
""",
    ),
    "Members": (
        r"""
   {sun}.------.{o}______
 {gold}.- A - Z       {o}'------------.
 {case}| GASCAST OPERATOR CALLBOOK |
 {sea}| ------------------------- |
 {shade}'---------------------------'
""",
        r"""
{sky}.-----------------.
{paper}| {red}QSL {paper}| -- .- ..  |
{paper}|-----+-----------|
{paper}| {case}TO  {paper}| ________  |
{case}'-----------------'
""",
    ),
    "Mail": (
        r"""
  {i}_______________________     {sky}.------------.
 {sky}/______________________/{sea}|{t}    {paper}|'-.{cloud}      {paper}.-'|
{case}| {gold}R T T Y{case}     {hot}o{case}  {sun}o{case}  {signal}o{case}   |{sea}|{t}    {paper}|   '-..-'   |
{case}| {lcd}[:::::::::]{case}   {steel}.---.{case}   |{sea}|{t}    {paper}|   .'{red}(){paper}'.   |
{case}| {steel}[_][_][_][_]{case} {steel}(  o  ){case}  |{sea}|{t}    {paper}|.-'      '-.|
{sea}|______________'---'____|/{t}    {case}'------------'
""",
        r"""
    {sun}.----------------------------.
   {gold}/ o o o o o o o o o o o o o  /
  {paper}/    oo   ooo    oo    o     /
 {gold}/ o o o o o o o o o o o o o  /
{o}/____________________________/
""",
    ),
    "News": (
        r"""
{sky}.----------------------------------.
{case}| {gold}G A S C A S T    B U L L E T I N{case} |
{paper}| ================================ |{t}__.
{paper}| {steel}+---------+{paper}  --------  --------  |{sea}  |
{paper}| {sea}|  /\ /\  |{paper}  ------    --------  |{sea}  |
{paper}| {case}+---------+{paper}  --------  ------    |{sea}  |
{case}'----------------------------------'{shade}--'
""",
        r"""
   {i}______________________
  {paper}/ ::::::  :::::::: :: /{sea}|
 {paper}/ :::::::  ::::::  :: /{sea} |
{paper}/_____________________/{sea}  |
{case}|=====================|{sea} /
{sea}|_____________________|/
""",
    ),
    "DX Cluster": (
        r"""
{t}  \  {a}|{t}  /          {a}. - - - - .           {t}\  {a}|{t}  /
{i}---\ | /---     {a}.-'           '-.      {i}---\ | /---
    {i}\|/       {o}.'      {gold} CQ DX {o}      '.      {i}\|/
    {steel}/X\{t}         {i}_/\_          _/\_         {steel}/X\
   {sea}/_X_\{t}     {sea}__/    \___/\___/    \__{t}     {sea}/_X_\
  {case}/__X__\{shade}    ~ ~~~~ ~~~~~~ ~~~~ ~~~~     {case}/__X__\
""",
        r"""
   {i}.-------.             {i}.-------.
  {sea}.'  .-.  '.{t}   {a}--->    {sea}.'  .-.  '.
 {shade}(    {sky}({gold}+{sky}){shade}    ){t}         {shade}(    {sky}({gold}+{sky}){shade}    )
  {sea}'.  '-'  .'{t}   {a}<---    {sea}'.  '-'  .'
   {t}'-------'             {t}'-------'
""",
    ),
    "Reverse Beacon Network": (
        r"""
{sky}.---------------------------------------------.
{case}| {gold}CW {case}|{shade}   .    :    .    :    .    :    .  {case}| {signal}o{case} |
{case}|    |{lcd}__|\__  _/\_ _|\___  /\_  ___|\__   {case}|   |
{case}|    |{lcd}      \/    V      \/   \/      \/  {case}| {hot}o{case} |
{case}|    +----+----+----+----+----+----+----+-+   |
{sea}| {steel}[_] [_] [_]{sea}     {dial}(o) (o){sea}     {shade}|||||||||{sea}       |
{shade}'---------------------------------------------'
""",
        r"""
       {sky}.-------------.
    {paper}.-'  ___________  '-.
  {sea}.'  .-'{t}           {sea}'-.  '.
 {sea}/   /{t}                 {sea}\   \
{t}| {case}[:::]{t}               {case}[:::]{t} |
 {t}\{sea}[:::]{t}               {sea}[:::]{t}/
  {b}'---'               {b}'---'
""",
    ),
    "HF Propagation": (
        r"""
    {shade}. . . . . . . . . . . . . . . . . . . .
     {sun}.---.{t}         {sun}.---.{t}         {sun}.---.
   {a}.'     '.     .'     '.     .'     '.
  {steel}/|\{t}       {a}'._.'         '._.'       {steel}/|\
 {case}/_|_\{sea}_____.---~~----.___.---~~----._{case}/_|_\
 {shade}~~~~ ~~~~~~ ~~~ ~~~~~~ ~~~~~ ~~ ~~~~~~ ~~
""",
        r"""
      {sky}.---------.
   {sea}.-'   / | \   '-.
  {sea}/----./--+--\.----\
 {steel}|-----|---{gold}+{steel}---|-----|
  {sea}\----'\--+--/'----/
   {shade}'-.   \ | /   .-'
      {b}'---------'
""",
    ),
    "APRS": (
        r"""
{sky}.---------.{t}        {o}. . . .             {a}|
{case}| {gold}GPS FIX{case} |{t}      {o}.'       '.         {i}--+--
{case}| {lcd}+--*--+{case} |{t}     {a})))       (((         {i}/|\
{case}| {lcd}| /   |{case} |{t}        {w}|                  {steel}/X\
{case}| {lcd}+-'---+{case} |{t}        {w}|{sun}.------.{t}         {sea}/_X_\
{sea}| {dial}o  o  o{sea} |{t}     {gold}__/{steel}[]__[]{gold}\__{t}        {sea}/__X__\
{shade}'---------'{t}   {hot}'--{w}(o){hot}----{w}(o){hot}--'{t}     {case}[_______]
""",
        r"""
{sky}.-----+-----+-----+-----.
{sea}|     :   {steel}/\{sea}:    {hot}*{sea}:     |
{sea}+.....:..{steel}/  \_{sea}..{dial}/{sea}.+.....+
{sea}| {signal}o{dial}---+-----+--'  {sea}:     |
{shade}'-----+-----+-----+-----'
""",
    ),
}
