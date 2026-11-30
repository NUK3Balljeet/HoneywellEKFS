"""Capture the existing singular-Q covariance guard failure without changing it."""
import json
from pathlib import Path
import numpy as np
import honeywell_nav.covariance as covariance
import isolate_family1_failures as experiment

def main():
    original=covariance.checked_covariance
    findings=[]
    def inspect(value,size=15,**kwargs):
        try:
            return original(value,size,**kwargs)
        except ValueError as exc:
            matrix=np.asarray(value)
            if matrix.shape==(size,size):
                values=np.linalg.eigvalsh((matrix+matrix.T)/2)
                findings.append(dict(error=str(exc),name=kwargs.get("name"),
                    absolute_min_eigenvalue=values[0],max_abs=np.max(np.abs(matrix)),
                    eigenvalues=values,matrix=matrix))
            raise
    experiment.initialize(experiment.context())
    try:
        covariance.checked_covariance=inspect
        result=experiment.safe_inertial(("gyro_noise",1.,800000))
    finally:
        covariance.checked_covariance=original
    target=Path("docs/family1_failure_isolation/numerical_probe.json")
    target.write_text(json.dumps(dict(trial_failure=result.get("failure"),diagnostics=findings),
                     default=experiment.encode,indent=2),encoding="utf-8")

if __name__=="__main__":main()
