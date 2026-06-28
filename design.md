look at basic-mockup.png and basic-mockup.html,
    the the greyish blobs are going to be images converted into ascii art,
        these images size can be a random size from a lowest size threshold to biggest size threshold 
        i have denoted the the max and min sizes in the files.
    the middle is going to be a box with text (uncdax) in it, using 50 Textual rich styles (color/bold/italic/etc) that keep switching ("fonts" => rich styles, since terminals can't load real font faces),
        each of the 6 letters is styled individually, each picking its own random style from the 50, updated on a small left-to-right per-letter time offset so the style changes ripple across the word like a wave
        it always stays on top at max 25% of the image under this box 
    the images are placed randomly in the tui,
        rules: avoid overalap between images if theirs still space left
        also the new images are on top of older images if everything is filled up
    it should be hosted in the termail built in tui 
    render each image as full-color per-pixel ASCII art: brightness ramp glyphs (e.g. " .:-=+*#%@"), each cell colored with that pixel's actual truecolor (24-bit). (supersedes earlier "dominant color" idea)
    image source: local folder; new images picked up on a manual refresh key (no background watcher), placed respecting no-overlap, going on top only when canvas is full