# Rebuilds interp/proofs/Invariants.antt from the reference file, keeping the paragraphs of interp that
# name the loops of local.rt, and its import paragraph lines that the reference does not have.
import sys
r=open("reference/proofs/Invariants.antt").read().split("\n\n")
i=open("interp/proofs/Invariants.antt").read().split("\n\n")
mine=[p for p in i if ("local-run" in p or "local-plain" in p)]
imports_mine=[p for p in mine if p.lstrip().startswith("from ") or "\nfrom " in p[:200] and " use " in p.split("\n")[0]]
out=[]; done=False
for p in r:
    if "local-run" in p or "local-plain" in p:
        first=p.lstrip().split("\n")[0]
        if " use " in first or first.startswith("from ") or first.startswith("pub from"):
            # the import paragraph: the reference lines, with the loop names of interp
            imp=[q for q in mine if q.lstrip().split("\n")[0].startswith(("from ","pub from"))]
            ref_lines=p.split("\n"); my_lines=imp[0].split("\n") if imp else []
            keep=[l for l in ref_lines if "local-run" not in l]
            own=[l for l in my_lines if ("local-run" in l or "local-plain" in l) or l not in ref_lines and l not in keep]
            # put own lines where the reference had its local-run line
            res=[]
            placed=False
            for l in ref_lines:
                if "local-run" in l:
                    if not placed: res+= [x for x in my_lines if "local-run" in x or "local-plain" in x]; placed=True
                else: res.append(l)
            extra=[x for x in my_lines if x not in res and x not in ref_lines]
            out.append("\n".join(res+extra))
        elif not done:
            out+= [q for q in mine if not q.lstrip().split("\n")[0].startswith(("from ","pub from"))]; done=True
    else:
        out.append(p)
open("interp/proofs/Invariants.antt","w").write("\n\n".join(out))
