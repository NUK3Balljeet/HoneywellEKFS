"""Multi-epoch, multi-start Doppler/height MAP initialization with clock nuisances.

No truth/trajectory callbacks, RF identity discovery, TLE retrieval or EKF gate
relaxation. A local polynomial receiver path is checked on withheld RF epochs.
All carriers/associations/noise/priors must be independently supplied. Gaussian
clock diffusion and barometric bias RW are correlated across epochs, not iid R.
"""

from dataclasses import dataclass
import numpy as np
from scipy.linalg import block_diag,cho_factor,cho_solve,solve_triangular
from scipy.optimize import least_squares
from scipy.stats import chi2

from .covariance import checked_covariance

C=299792458.


def clock_covariance(t,s,qy,qd):
    t=np.asarray(t,float)[:,None];s=np.asarray(s,float)[None,:];m=np.minimum(t,s)
    return qy*m+qd*(t*s*m-(t+s)*m*m/2+m**3/3)


@dataclass(frozen=True)
class BatchData:
    times_s: object
    positions_sat_e_m: object
    velocities_sat_e_mps: object
    frequencies_hz: object
    available: object
    carriers_hz: object
    height_m: object
    height_sigma_m: object
    pressure_reference_sensitivity_m_per_pa: object
    provenance: str

    def __post_init__(self):
        t=np.array(self.times_s,float,copy=True);r=np.array(self.positions_sat_e_m,float,copy=True)
        v=np.array(self.velocities_sat_e_mps,float,copy=True);z=np.array(self.frequencies_hz,float,copy=True)
        valid=np.array(self.available,bool,copy=True);f=np.array(self.carriers_hz,float,copy=True)
        if t.ndim!=1 or len(t)<3 or t[0]!=0 or np.any(np.diff(t)<=0) or not np.all(np.isfinite(t)):
            raise ValueError('strictly increasing relative seconds starting at 0 required')
        if r.shape!=(len(t),len(f),3) or v.shape!=r.shape or z.shape!=(len(t),len(f)) or valid.shape!=z.shape:
            raise ValueError('batch array shapes disagree')
        if not np.all(np.isfinite(r)) or not np.all(np.isfinite(v)) or np.any(f<=0) or not np.all(np.isfinite(f)) or not np.all(np.isfinite(z[valid])):
            raise ValueError('nonfinite orbit/observations or invalid carrier')
        for name,value in [('times_s',t),('positions_sat_e_m',r),('velocities_sat_e_mps',v),
                           ('frequencies_hz',z),('available',valid),('carriers_hz',f)]:
            value.setflags(write=False);object.__setattr__(self,name,value)
        for name in ['height_m','height_sigma_m','pressure_reference_sensitivity_m_per_pa']:
            value=np.array(getattr(self,name),float,copy=True)
            if value.shape!=t.shape or not np.all(np.isfinite(value)) or (name=='height_sigma_m' and np.any(value<=0)):
                raise ValueError('finite height arrays/positive sigma required')
            value.setflags(write=False);object.__setattr__(self,name,value)
        if not isinstance(self.provenance,str) or not self.provenance.strip():raise ValueError('measurement provenance required')


@dataclass(frozen=True)
class CoarsePrior:
    position_e_m: object
    velocity_e_mps: object
    local_to_ecef: object
    up_e: object
    height_plane_origin_dot_m: float
    height_datum_m: float
    position_sigma_horizontal_m: float
    position_sigma_vertical_m: float
    velocity_sigma_mps: float
    acceleration_sigma_mps2: float
    jerk_sigma_mps3: float
    oscillator_sigma: float
    drift_sigma_per_s: float
    reference_sigma_pa: float
    bias_sigma_m: float
    transmitter_covariance: object
    rf_sigma_hz: float
    offset_diffusion_per_sqrt_s: float
    drift_diffusion_per_s_per_sqrt_s: float
    baro_bias_diffusion_m_per_sqrt_s: float
    provenance: str

    def __post_init__(self):
        for name in ['position_e_m','velocity_e_mps','up_e']:
            a=np.array(getattr(self,name),float,copy=True)
            if a.shape!=(3,) or not np.all(np.isfinite(a)):raise ValueError('finite ECEF vectors required')
            a.setflags(write=False);object.__setattr__(self,name,a)
        r=np.array(self.local_to_ecef,float,copy=True)
        if r.shape!=(3,3) or not np.allclose(r.T@r,np.eye(3),atol=1e-10) or np.linalg.det(r)<0:
            raise ValueError('proper local/ECEF rotation required')
        r.setflags(write=False);object.__setattr__(self,'local_to_ecef',r)
        if not np.isclose(np.linalg.norm(self.up_e),1):raise ValueError('unit height normal required')
        for name in ['position_sigma_horizontal_m','position_sigma_vertical_m','velocity_sigma_mps',
            'acceleration_sigma_mps2','jerk_sigma_mps3','oscillator_sigma','drift_sigma_per_s',
            'reference_sigma_pa','bias_sigma_m','rf_sigma_hz']:
            if not np.isfinite(getattr(self,name)) or getattr(self,name)<=0:raise ValueError('positive finite prior/noise required: '+name)
        for name in ['offset_diffusion_per_sqrt_s','drift_diffusion_per_s_per_sqrt_s','baro_bias_diffusion_m_per_sqrt_s']:
            if not np.isfinite(getattr(self,name)) or getattr(self,name)<0:raise ValueError('nonnegative diffusion required')
        tx=np.asarray(self.transmitter_covariance,float)
        tx=checked_covariance(tx,len(tx),name='coarse transmitter prior');np.linalg.cholesky(tx)
        tx.setflags(write=False);object.__setattr__(self,'transmitter_covariance',tx)
        if not isinstance(self.provenance,str) or not self.provenance.strip():raise ValueError('prior provenance required')


class CoarseProblem:
    def __init__(self,data,prior,*,training_end_s,validation_end_s,motion_order=2):
        if not isinstance(data,BatchData) or not isinstance(prior,CoarsePrior):raise TypeError('explicit batch data and prior required')
        if motion_order not in (2,3):raise ValueError('quadratic/cubic path only')
        if not 0<training_end_s<validation_end_s<=data.times_s[-1]:raise ValueError('disjoint train/holdout time ranges required')
        if len(data.carriers_hz)!=len(prior.transmitter_covariance):raise ValueError('one transmitter prior per supplied carrier')
        self.data,self.prior,self.order=data,prior,motion_order
        self.kin=3*(motion_order+1);self.clock=self.kin;self.ref=self.kin+2;self.tx=self.kin+4
        self.n=self.tx+len(data.carriers_hz)
        mean=np.zeros(self.n);mean[:3]=prior.position_e_m;mean[3:6]=prior.velocity_e_mps
        rotation=prior.local_to_ecef
        pos=rotation@np.diag([prior.position_sigma_horizontal_m**2]*2+[prior.position_sigma_vertical_m**2])@rotation.T
        blocks=[pos,np.eye(3)*prior.velocity_sigma_mps**2,np.eye(3)*prior.acceleration_sigma_mps2**2]
        if motion_order==3:blocks.append(np.eye(3)*prior.jerk_sigma_mps3**2)
        blocks.extend([np.diag([prior.oscillator_sigma**2,prior.drift_sigma_per_s**2]),
                       np.diag([prior.reference_sigma_pa**2,prior.bias_sigma_m**2]),prior.transmitter_covariance])
        self.mean=mean;self.root=np.linalg.cholesky(block_diag(*blocks))
        self.rf_train=np.argwhere(data.available&(data.times_s[:,None]<=training_end_s))
        self.rf_test=np.argwhere(data.available&(data.times_s[:,None]>training_end_s)&(data.times_s[:,None]<=validation_end_s))
        self.h_train=np.flatnonzero((data.times_s>0)&(data.times_s<=training_end_s))
        self.train_end=training_end_s;self.end=validation_end_s
        if len(self.rf_train)<6 or len(self.rf_test)<2:raise ValueError('insufficient train/withheld RF observations')
        self.z=np.r_[data.frequencies_hz[tuple(self.rf_train.T)],data.height_m[self.h_train]]
        self.cov=self.noise_cov(self.rf_train,self.rf_train,True)
        self.chol=np.linalg.cholesky(self.cov)

    def noise_cov(self,rows_a,rows_b,same=False):
        d,p=self.data,self.prior
        ta=d.times_s[rows_a[:,0]];tb=d.times_s[rows_b[:,0]]
        fa=d.carriers_hz[rows_a[:,1]];fb=d.carriers_hz[rows_b[:,1]]
        clock=clock_covariance(ta,tb,p.offset_diffusion_per_sqrt_s**2,p.drift_diffusion_per_s_per_sqrt_s**2)*fa[:,None]*fb[None,:]
        if same:clock=clock+np.eye(len(ta))*p.rf_sigma_hz**2
        # Training covariance also includes barometer rows with correlated bias RW.
        if same and rows_a is self.rf_train:
            t=d.times_s[self.h_train]
            height=np.diag(d.height_sigma_m[self.h_train]**2)+p.baro_bias_diffusion_m_per_sqrt_s**2*np.minimum(t[:,None],t[None,:])
            return block_diag(clock,height)
        return clock

    def model(self,x,rows,heights=()):
        d,p=self.data,self.prior;n=self.n
        t=d.times_s[rows[:,0]];sat=d.positions_sat_e_m[tuple(rows.T)];sv=d.velocities_sat_e_mps[tuple(rows.T)]
        r=x[:3]+t[:,None]*x[3:6]+.5*t[:,None]**2*x[6:9]
        v=x[3:6]+t[:,None]*x[6:9]
        if self.order==3:r+=t[:,None]**3*x[9:12]/6;v+=.5*t[:,None]**2*x[9:12]
        line=sat-r;rho=np.linalg.norm(line,axis=1)
        if np.any(rho<=1):raise ValueError('degenerate coarse geometry')
        u=line/rho[:,None];relative=sv-v;f=d.carriers_hz[rows[:,1]];k=f/C
        values=-k*np.sum(u*relative,axis=1)+f*(x[self.tx+rows[:,1]]-x[self.clock]-t*x[self.clock+1])
        hr=k[:,None]*(relative-u*np.sum(u*relative,axis=1)[:,None])/rho[:,None]
        hv=k[:,None]*u;h=np.zeros((len(t),n))
        h[:,:3]=hr;h[:,3:6]=t[:,None]*hr+hv;h[:,6:9]=.5*t[:,None]**2*hr+t[:,None]*hv
        if self.order==3:h[:,9:12]=t[:,None]**3*hr/6+.5*t[:,None]**2*hv
        h[:,self.clock]=-f;h[:,self.clock+1]=-f*t
        h[np.arange(len(t)),self.tx+rows[:,1]]=f
        if len(heights):
            th=d.times_s[heights];rh=x[:3]+th[:,None]*x[3:6]+.5*th[:,None]**2*x[6:9]
            if self.order==3:rh+=th[:,None]**3*x[9:12]/6
            z=p.height_datum_m+rh@p.up_e-p.height_plane_origin_dot_m-d.pressure_reference_sensitivity_m_per_pa[heights]*x[self.ref]+x[self.ref+1]
            hb=np.zeros((len(th),n));hb[:,:3]=p.up_e;hb[:,3:6]=th[:,None]*p.up_e;hb[:,6:9]=.5*th[:,None]**2*p.up_e
            if self.order==3:hb[:,9:12]=th[:,None]**3*p.up_e/6
            hb[:,self.ref]=-d.pressure_reference_sensitivity_m_per_pa[heights];hb[:,self.ref+1]=1
            values=np.r_[values,z];h=np.vstack((h,hb))
        return values,h

    def residual(self,z):
        values,_=self.model(self.mean+self.root@z,self.rf_train,self.h_train)
        return np.r_[solve_triangular(self.chol,values-self.z,lower=True),z]

    def jacobian(self,z):
        _,h=self.model(self.mean+self.root@z,self.rf_train,self.h_train)
        return np.vstack((solve_triangular(self.chol,h@self.root,lower=True),np.eye(self.n)))

    def solve(self,*,multistart=True,search_spacing_m=20000):
        starts=[(0,0)] if not multistart else [(a,b) for a in (-search_spacing_m,0,search_spacing_m) for b in (-search_spacing_m,0,search_spacing_m)]
        trials=[];best=None
        for north,east in starts:
            displacement=np.zeros(self.n);displacement[:3]=self.prior.local_to_ecef@np.array([north,east,0])
            z0=solve_triangular(self.root,displacement,lower=True)
            solution=least_squares(self.residual,z0,jac=self.jacobian,method='trf',max_nfev=150,ftol=1e-9,xtol=1e-9,gtol=1e-9)
            x=self.mean+self.root@solution.x
            trials.append({'start_north_east_m':[float(north),float(east)],'success':bool(solution.success),
                'cost':float(solution.cost),'evaluations':solution.nfev,'position_e_m':x[:3].tolist()})
            if solution.success and (best is None or solution.cost<best.cost):best=solution
        if best is None:return {'accepted':False,'reason':'no_optimizer_success','trials':trials}
        x=self.mean+self.root@best.x;j=self.jacobian(best.x)
        cz=cho_solve(cho_factor(j.T@j,lower=True),np.eye(self.n));cov=self.root@cz@self.root.T
        train,h=self.model(x,self.rf_train,self.h_train);residual=self.z-train
        # Posterior predictive test properly conditions correlated clock noise.
        test,ht=self.model(x,self.rf_test)
        k=np.hstack((self.noise_cov(self.rf_test,self.rf_train),np.zeros((len(self.rf_test),len(self.h_train)))))
        cinv=cho_solve((self.chol,True),np.eye(len(self.z)))
        hc=ht-k@cinv@h
        predicted=test+k@cinv@residual
        s=self.noise_cov(self.rf_test,self.rf_test,True)-k@cinv@k.T+hc@cov@hc.T
        observed=self.data.frequencies_hz[tuple(self.rf_test.T)]
        innovation=observed-predicted
        nis=float(innovation@cho_solve(cho_factor(s,lower=True),innovation))
        # Condition current clock diffusion / baro bias on the training noise.
        tau=self.end;p=self.prior;rows=self.rf_train;t=self.data.times_s[rows[:,0]];f=self.data.carriers_hz[rows[:,1]]
        proc_k=np.zeros((3,len(self.z)))
        proc_k[0,:len(t)]=-f*clock_covariance([tau],t,p.offset_diffusion_per_sqrt_s**2,p.drift_diffusion_per_s_per_sqrt_s**2)[0]
        proc_k[1,:len(t)]=-f*p.drift_diffusion_per_s_per_sqrt_s**2*t*t/2
        proc_k[2,len(t):]=p.baro_bias_diffusion_m_per_sqrt_s**2*np.minimum(tau,self.data.times_s[self.h_train])
        qy,qd,qb=p.offset_diffusion_per_sqrt_s**2,p.drift_diffusion_per_s_per_sqrt_s**2,p.baro_bias_diffusion_m_per_sqrt_s**2
        proc_cov=np.array([[qy*tau+qd*tau**3/3,qd*tau*tau/2,0],[qd*tau*tau/2,qd*tau,0],[0,0,qb*tau]])-proc_k@cinv@proc_k.T
        b=-proc_k@cinv@h;proc_mean=proc_k@cinv@residual
        # Output [r(tau),v(tau),y(tau),d(tau),p0error,bias(tau),tx errors].
        a=np.zeros((10+len(self.data.carriers_hz),self.n));a[:3,:3]=np.eye(3);a[:3,3:6]=np.eye(3)*tau
        a[:3,6:9]=np.eye(3)*tau*tau/2;a[3:6,3:6]=np.eye(3);a[3:6,6:9]=np.eye(3)*tau
        if self.order==3:a[:3,9:12]=np.eye(3)*tau**3/6;a[3:6,9:12]=np.eye(3)*tau*tau/2
        a[6,self.clock]=1;a[6,self.clock+1]=tau;a[7,self.clock+1]=1;a[8,self.ref]=1;a[9,self.ref+1]=1
        a[10:,self.tx:]=np.eye(len(self.data.carriers_hz))
        select=np.zeros((len(a),3));select[6,0]=1;select[7,1]=1;select[9,2]=1
        mean=a@x+select@proc_mean;mapping=a+select@b
        posterior=mapping@cov@mapping.T+select@proc_cov@select.T
        posterior=checked_covariance(posterior,len(a),name='coarse current-state posterior')
        local=p.local_to_ecef.T@posterior[:3,:3]@p.local_to_ecef
        major=float(np.sqrt(chi2.ppf(.95,2)*np.linalg.eigvalsh(local[:2,:2])[-1]))
        ambiguity=any(trial['success'] and 2*(trial['cost']-best.cost)<chi2.ppf(.95,2) and
            np.linalg.norm(np.array(trial['position_e_m'])-x[:3])>1000 for trial in trials)
        accepted=bool(nis<=chi2.ppf(.99,len(innovation)) and major<=500 and not ambiguity)
        sv=np.linalg.svd(j[:-self.n],compute_uv=False)
        return {'accepted':accepted,'reason':'accepted' if accepted else ('ambiguous_modes' if ambiguity else 'withheld_innovation_rejected' if nis>chi2.ppf(.99,len(innovation)) else 'horizontal_uncertainty_exceeds_500m'),
            'trials':trials,'time_s':tau,'mean':mean,'covariance':posterior,'parameter_mean':x,'parameter_covariance':cov,
            'horizontal_95_major_m':major,'withheld_nis':nis,'withheld_dimension':len(innovation),'withheld_threshold':float(chi2.ppf(.99,len(innovation))),
            'data_scaled_singular_values':sv,'data_rank_at_1e7':int(np.sum(sv>sv[0]*1e-7)),
            'data_dimension':self.n,'training_data_count':len(self.z),'cost':float(best.cost),
            'provenance':self.data.provenance+'; '+self.prior.provenance,
            'meaning':'local polynomial-path MAP, conditioned diffusion/nuisance uncertainty; not global convergence or RF identification'}
