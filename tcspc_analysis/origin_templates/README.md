# Origin graph templates for the .opju export

`opju_builder.py` uses a graph template (`.otpu`) from this folder when there is
one with the graph's name, and Origin's own template ("contour" for the map,
"line" for the rest) otherwise:

| File | Graph of the sheet |
|---|---|
| `TRES_map.otpu` | TRES_map (contour) |
| `TRES_steady_state.otpu` | Steady_state |
| `TRES_decays.otpu` | Decays |
| `TRES_EADS.otpu` | EADS |
| `TRES_DADS.otpu` | DADS |
| `TRES_kinetics_fit.otpu` | Kinetics_fit |

To make one: build the graph the way you want it in Origin, then with the graph
window active use File > Save Template As, and save it here under that name.
A template keeps its own axes and titles (they are not reset after plotting).
