"""Starter library and machine, taken from the example programs in examples/linuxcnc."""

from __future__ import annotations

from .model import Feature, Hardware, Machine, Tool


def machine():
    return Machine(
        tools=[
            Tool("hinge-mill", "Hinge mill", "hinge", 21, 15, 1, 1300, 1500, 1000, 5, 45, 45),
            Tool("lock-mill", "Lock mill", "lock", 22, 15, 1, 3000, 3000, 1000, 6, 45, 100),
            Tool("face-mill", "Face mill", "face", 1, 8, 0, 12000, 1500, 500, 4, 45, 50),
        ]
    )


def library():
    return [
        Hardware(
            id="concealed-111",
            kind="hinge",
            name="Concealed hinge 111",
            notes="From Hinge_concealed. Position is the top end of the plate.",
            datum=-55.5,
            features=[
                Feature(id="plate", name="Plate", length=111, width=23.5, depth=7),
                Feature(id="body", name="Body", length=77.5, width=23.5, depth=37),
            ],
        ),
        Hardware(
            id="entrance-150",
            kind="hinge",
            name="Entrance hinge 150",
            notes="From Hinge_entrance. The plate runs out over the face.",
            ref="face",
            datum=-75.2,
            features=[
                Feature(
                    id="plate",
                    shape="pocket",
                    name="Plate",
                    v=16.075,
                    length=150.4,
                    width=32.15,
                    radius=15,
                    depth=3.3,
                    open=True,
                ),
                Feature(
                    id="bore", shape="hole", name="Bore", u=-39.98, v=16.95, length=20, width=20, depth=10.3
                ),
            ],
        ),
        Hardware(
            id="mortise-235",
            kind="lock",
            name="Mortise lock 235",
            notes="From Lock_normal. Height is the handle axis, 80 mm below the plate's top end.",
            datum=-37.5,
            features=[
                Feature(id="plate", name="Faceplate", length=235, width=22, depth=3),
                Feature(id="body", name="Lock body", length=160, width=18, depth=83, entry="plunge"),
            ],
        ),
        Hardware(
            id="handle-euro",
            kind="handle",
            name="Handle and euro cylinder",
            notes="Generic holes. Set the sizes and spacing from your lock before cutting.",
            backset=50,
            features=[
                Feature(id="spindle", shape="hole", name="Handle", side="face", length=20, width=20, through=True, depth=40),
                Feature(id="cam", shape="hole", name="Cylinder", side="face", u=72, length=17.5, width=17.5, through=True, depth=40),
                Feature(id="body", name="Cylinder body", side="face", u=83, length=22, width=10.5, through=True, depth=40),
            ],
        ),
    ]
