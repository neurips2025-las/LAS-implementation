"""CPU regression tests for this repository's numerical contract.
Run from repository root: python -m unittest discover -s tests -p 'test_nls_rad_complex_modulus.py' -v
The notebook is tested by executing its native class/method definitions only;
no model training or cached outputs are used.
"""
from __future__ import annotations
import ast, itertools, json, math, pathlib, types, unittest, warnings, runpy
from decimal import Decimal, localcontext
import numpy as np
ROOT = pathlib.Path(__file__).resolve().parents[1]
import torch
torch.set_num_threads(1)

SOURCE = ROOT / 'LAS-mains/NonLinear-Schrodinger1D/code/PINN_training.ipynb'

def namespace(text,names,**extras):
 env={**extras}
 body=[n for n in ast.parse(text).body if isinstance(n,(ast.ClassDef,ast.FunctionDef)) and n.name in names]
 assert {n.name for n in body}==set(names)
 exec(compile(ast.Module(body=body,type_ignores=[]),'<repository source definitions>','exec'),env)
 return env

class LAS(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  code=''.join(json.loads(SOURCE.read_text())['cells'][0]['source'])
  tree=ast.parse(code)
  sample=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='RADSampler')
  m=next(n for n in sample.body if isinstance(n,ast.FunctionDef) and n.name=='update')
  selected=[]
  for node in m.body:
   if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id in ('residual_real','residual_imag','err') for t in node.targets):
    if selected and node.targets[0].id=='err' and 'self' in ast.unparse(node.value):break
    selected.append(node)
  cls.expr=compile(ast.Module(body=selected,type_ignores=[]),'<pinned LAS RAD residual>','exec')
  cls.sampler=sample
  cls.native_loss=next(m for n in tree.body if isinstance(n,ast.ClassDef) for m in n.body if isinstance(m,ast.FunctionDef) and m.name=='PhysicsLoss')
 def al(self,rows):
  a,b=torch.tensor(rows,dtype=torch.float64).T
  z=torch.zeros_like(a)
  g=dict(torch=torch,uf_xx=2*a,vf_xx=z,uf_t=b,vf_t=z,uf=z,vf=z)
  exec(self.expr,g)
  return g['err'].numpy()
 def test_complex_modulus_and_rotations(self):
  xy=[(a,b) for a,b in itertools.product(range(-4,5),repeat=2)]
  ref=np.array([abs(complex(a,b)) for a,b in xy])
  for rows in [xy,[(-b,a) for a,b in xy],[(-.6*a-.8*b,.8*a-.6*b) for a,b in xy]]:
   np.testing.assert_allclose(self.al(rows),ref,rtol=1e-14,atol=1e-14)
 def test_nonunit_exponent_input(self):
  # A 3+4i residual has absolute value 5, not abs(9+4) or squared modulus 25.
  np.testing.assert_allclose(self.al([(3,4),(0,1)]),[5,1],rtol=0,atol=0)
 def test_full_native_sampler_update_matches_physicsloss(self):
  class Proxy:
   def __getattr__(self,n):return getattr(torch,n)
   def multinomial(self,w,n,replacement):
    self.weight=w.detach().clone()
    self.candidate_count=len(w)
    return torch.arange(n)
  proxy=Proxy()
  env=dict(torch=proxy,np=np)
  exec(compile(ast.Module(body=[self.sampler,self.native_loss],type_ignores=[]),'<LAS AST definitions>','exec'),env)
  class Model:
   device=torch.device('cpu')
   def forward(self,z):
    self.grid=z
    x,t=z.T
    return torch.stack((.1*x.square()+t,.2*x.square()-.3*t),dim=1)
  model=Model(); torch.manual_seed(713)
  sampler=env['RADSampler'](11,model.device,2.,1.)
  with warnings.catch_warnings():
   warnings.simplefilter('ignore',UserWarning); sampler.update(model)
  _,sq=env['PhysicsLoss'](model,model.grid)
  q=sq.detach().numpy()
  expected=q/q.mean()+1
  expected/=expected.sum()
  self.assertEqual(proxy.candidate_count,11)
  self.assertEqual(sampler.XTGrid.shape,(11,2))
  np.testing.assert_allclose(proxy.weight.numpy(),expected,rtol=2e-6,atol=1e-8)
 def test_pure_imaginary_unit_and_zero_controls(self):
  np.testing.assert_array_equal(self.al([(0,0),(0,1),(0,-1)]),[0,1,1])


if __name__ == "__main__":
 unittest.main(verbosity=2)
