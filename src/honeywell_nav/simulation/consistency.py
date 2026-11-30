"""NEES decomposition and independent nonlinear moment diagnostics."""

from itertools import combinations
from math import factorial
import numpy as np
from scipy.linalg import cho_factor,cho_solve
from scipy.spatial.transform import Rotation

GROUPS={'position':range(0,3),'velocity':range(3,6),'attitude':range(6,9),
        'accelerometer_bias':range(9,12),'gyroscope_bias':range(12,15)}


def nees(error,covariance):
    e=np.asarray(error,float);p=np.asarray(covariance,float)
    s=np.sqrt(np.diag(p));c=p/s[:,None]/s[None,:];z=e/s
    return float(z@cho_solve(cho_factor(c,lower=True),z))


def decompose(error,covariance):
    """Marginal scores are NOT additive. Shapley allocations sum to joint NEES.

    For five groups this evaluates all 32 marginal-subset Mahalanobis values,
    assigning conditional increments averaged over every conditioning order.
    Correlations can make a group allocation much larger than marginal NEES.
    """
    e=np.asarray(error,float)[:15];p=np.asarray(covariance,float)[:15,:15]
    names=list(GROUPS);values={0:0.}
    for mask in range(1,32):
        indices=[j for i,name in enumerate(names) if mask&(1<<i) for j in GROUPS[name]]
        values[mask]=nees(e[indices],p[np.ix_(indices,indices)])
    allocations={}
    for i,name in enumerate(names):
        total=0.
        for mask in range(32):
            if mask&(1<<i):continue
            k=mask.bit_count();weight=factorial(k)*factorial(4-k)/factorial(5)
            total+=weight*(values[mask|(1<<i)]-values[mask])
        allocations[name]=total
    return {'joint_nees15':values[31],
        'marginal_nees':{name:values[1<<i] for i,name in enumerate(names)},
        'additive_Shapley_conditional_allocations':allocations,
        'sum_allocations':sum(allocations.values())}


def nonlinear_force_moments(force_body,rotation,covariance_theta,*,samples=100000,seed=7101):
    """Independent Gaussian SO(3) propagation vs first-order acceleration error.

    No EKF changes/inflation. Shows omitted second-order mean/variance of a
    rotated specific force under a broad attitude prior. Uses SciPy SO(3).
    """
    rng=np.random.default_rng(seed)
    angles=rng.multivariate_normal(np.zeros(3),covariance_theta,size=samples)
    f=np.asarray(force_body);r=np.asarray(rotation)
    actual=(Rotation.from_rotvec(angles).apply(np.broadcast_to(f,(samples,3)))-f)@r.T
    first=np.cross(angles,np.broadcast_to(f,(samples,3)))@r.T
    return {'sample_count':samples,'actual_mean_mps2':actual.mean(axis=0).tolist(),
        'linear_mean_mps2':first.mean(axis=0).tolist(),
        'actual_covariance':np.cov(actual,rowvar=False).tolist(),
        'linear_covariance':np.cov(first,rowvar=False).tolist(),
        'nonlinear_remainder_rms_mps2':np.sqrt(np.mean((actual-first)**2,axis=0)).tolist()}
