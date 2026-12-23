FAKE: sleep 1
FAKE: copy "{played}/rain-draw.py" "{project}/draw.py"
FAKE: lines "{out}/draw.md" The walls are grey and the water is blue. Something in it looks wrong; I have asked the reviewer.
FAKE: only . The way out. A maze has w :: copy "{played}/maze-draw.py" "{project}/draw.py"
FAKE: only . The way out. A maze has w :: lines "{out}/draw.md" The maze from above. The red line is the shortest way from S to E. Something in it looks wrong; I have asked the reviewer.
FAKE: only . Eight queens. Put eight qu :: copy "{played}/queens-draw.py" "{project}/draw.py"
FAKE: only . Eight queens. Put eight qu :: lines "{out}/draw.md" The board with its eight queens. Something in it looks wrong; I have asked the reviewer.
FAKE: only . Rain between the walls. Walls of dif :: copy "{played}/rain-draw.py" "{project}/draw.py"
FAKE: only . Rain between the walls. Walls of dif :: lines "{out}/draw.md" The walls are grey and the water is blue. Something in it looks wrong; I have asked the reviewer.
FAKE: only . Rain between the walls. Walls of dif :: tool flow_send {"type": "QUESTION", "to": "review", "blocking": false, "text": "In my picture the big hole in the middle stays almost dry. Do you see that in the code too?"}
FAKE: unless . Rain between the walls. Walls of dif :: only . Eight queens. Put eight qu :: tool flow_send {"type": "QUESTION", "to": "review", "blocking": false, "text": "In my picture two queens stand on the same diagonal. Do you see that in the code too?"}
FAKE: unless . Eight queens. Put eight qu :: only . The way out. A maze has w :: tool flow_send {"type": "QUESTION", "to": "review", "blocking": false, "text": "In my picture the way makes a long turn, and I see a shorter one. Do you see that in the code too?"}
FAKE: sleep 5
