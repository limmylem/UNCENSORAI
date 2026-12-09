"""Make a picture on the Mac (handled in brain.py, which shows progress and the picture in the chat)."""

TOOL = {
    "type": "function",
    "function": {
        "name": "make_picture",
        "description": ("Create a picture, drawing, photo, illustration, logo or artwork from a description, on the "
                        "user's own computer. Use it whenever the user asks you to draw, paint, make, create or "
                        "generate an image. To change a previous picture, write a complete new prompt based on the "
                        "previous one with the change applied."),
        "parameters": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": (
                    "A detailed English description for the image generator (40-80 words): subject, setting, "
                    "style (photo, oil painting, anime, 3D render…), lighting, colours and composition. Keep all "
                    "of the user's details. Put any words that must appear in the image in quotes.")},
                "shape": {"type": "string", "enum": ["square", "wide", "tall"],
                          "description": "wide for landscapes and wallpapers, tall for portraits and posters"},
            },
            "required": ["prompt"],
        },
    },
}


def run(prompt, shape="square"):
    raise RuntimeError("make_picture is handled by brain.py")
