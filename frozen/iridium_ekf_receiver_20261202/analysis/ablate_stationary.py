"""Score four observation combinations with the frozen filter on both roof runs."""
from dataclasses import replace
from pathlib import Path

from assess_convergence import DEFAULT_DIR, ROOT, end_and_ref, judge, summarize, write_csv
from stationary_filter import replay
from stationary_inputs import RunInputs


def run_ablation():
    results = []
    for day in ('1130', '1129'):
        inputs = RunInputs(ROOT, day)
        recorded = list(inputs.events())
        end, reference = end_and_ref(day)
        for cells, arrivals in ((True, True), (False, True), (True, False), (False, False)):
            events = (replace(event, xyz_m=event.xyz_m if cells else None,
                              timing=event.timing and arrivals)
                      if event.kind == 'ira' else event for event in recorded)
            outputs, _ = replay(inputs, events=events)
            summary = summarize(outputs, reference, inputs.start_s, end)
            east, north = judge.en(*outputs[-1, 1:3], reference)
            results.append(dict(run=day, broadcast_cells=cells, burst_arrivals=arrivals,
                                final_east_m=east, final_north_m=north, **summary))
    return results


if __name__ == '__main__':
    DEFAULT_DIR.mkdir(parents=True, exist_ok=True)
    destination = Path(DEFAULT_DIR, 'ablation.csv')
    write_csv(destination, run_ablation())
    print(destination)
