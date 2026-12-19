# Writes FastRun.antt with the fixed answers only (and not the one whose name has a number).
import os, sys
t=open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixed.antt')).read()
paras=t.split('\n\n')
paras=[p for p in paras if '@AFTER@' not in p]
open(sys.argv[1],'w').write('\n\n'.join(paras))
