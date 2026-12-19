# Writes FastRun.antt with the fixed answers only (and not the one whose name has a number).
import sys
t=open('/home/ubuntu/work/scratch/l3fast/fixed.antt').read()
paras=t.split('\n\n')
paras=[p for p in paras if '@AFTER@' not in p]
open(sys.argv[1],'w').write('\n\n'.join(paras))
