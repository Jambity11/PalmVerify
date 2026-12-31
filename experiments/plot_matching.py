"""Create presentation figures from the frozen open-set run, without photo or model access."""
import argparse
import csv
import json
from pathlib import Path

import matplotlib as mpl
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter
import numpy as np

NAMES = ["Fixed threshold", "FAR calibration", "Min. balanced error", "Max. accuracy",
         "K-Means", "Gaussian mixture", "Otsu", "Equal error"]
MATCHERS = ["Mean template", "Best of three", "Top-two mean", "Score and margin", "Background z-score", "Logistic regression",
            "Mean of scores", "Sharpness weights", "Per-hand calibration", "SVM", "Random forest",
            "3-NN vote", "K-means centers", "DBSCAN centers"]
INK, BLUE, AMBER, TEAL = "#163151", "#2164db", "#cc601d", "#008679"


def rows(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def chart(title, subtitle, height=6.4):
    fig = plt.figure(figsize=(14, height))
    fig.text(.06, .91, title, fontsize=22, weight="bold")
    fig.text(.06, .85, subtitle, fontsize=10, color="#4d6178")
    return fig


def export(fig, path):
    fig.savefig(path.with_suffix(".png"), dpi=160, facecolor="white")
    svg = path.with_suffix(".svg")
    fig.savefig(svg, facecolor="white", metadata={"Date": None})
    lines = svg.read_text(encoding="utf8").splitlines()
    svg.write_text("\n".join(line.rstrip() for line in lines) + "\n", encoding="utf8")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=Path("artifacts/runs/open-set-v1"))
    parser.add_argument("--font", default="DejaVu Sans")
    args = parser.parse_args()
    run = args.run
    mpl.rcParams.update({"svg.hashsalt":"palmverify", "font.family":args.font, "text.color":INK, "axes.labelcolor":INK,
                         "xtick.color":INK, "ytick.color":INK, "axes.spines.top":False,
                         "axes.spines.right":False, "axes.edgecolor":"#b7c6d8", "axes.unicode_minus":False})
    policy = json.loads((run/"selection.json").read_text(encoding="utf8"))
    dist = [r for r in rows(run/"validation-predictions.csv") if r["policy"]=="T0" and r["score"]]
    fit = policy["fit"]
    fig = chart("Top similarity scores for enrolled and unknown hands", "Validation  /  40 hands  /  Huawei gallery, Huawei and Xiaomi probes  /  Successful crops")
    ax = fig.add_axes([.08,.14,.86,.63])
    x = np.linspace(-.1, 1, 500)
    total = np.zeros_like(x)
    for i, name, color in [(0,"Unknown",AMBER),(1,"Enrolled",BLUE)]:
        scores = [float(r["score"]) for r in dist if int(r["registered"]) == i]
        ax.hist(scores,bins=np.linspace(-.1,1,56),weights=np.full(len(scores),1/len(dist)/.02),
                alpha=.40,color=color,label=f"{name}  {len(scores)} images")
        var = fit["gmm_variance"][i]
        total += fit["gmm_weight"][i]*np.exp(-.5*(x-fit["gmm_mean"][i])**2/var)/np.sqrt(2*np.pi*var)
    ax.plot(x,total,color=INK,lw=2,label="Gaussian mixture")
    for code,color,style in [("T1",TEAL,"-"),("T4",BLUE,":"),("T5",AMBER,"--")]:
        t = policy["candidates"][code]["threshold"]
        ax.axvline(t,color=color,ls=style,lw=2,label=f"{NAMES[int(code[1:])]}  {t:.3f}")
    ax.legend(frameon=False,loc="upper right",fontsize=10)
    ax.set(xlabel="Top cosine similarity", ylabel="Density", xlim=(-.1,1))
    export(fig, run/"distribution")

    fig = chart("Trade-off between false accepts and missed matches", "Mean template  /  Validation  /  Misses include rejections, wrong matches and crop failures")
    ax = fig.add_axes([.09,.14,.84,.63])
    sweep = rows(run/"validation-curve.csv")
    ts = np.array([float(r["threshold"]) for r in sweep])
    ax.plot(ts, [float(r["far"]) for r in sweep],color=AMBER,lw=2.6,label="False accept rate")
    ax.plot(ts, [1-float(r["dir"]) for r in sweep],color=BLUE,lw=2.6,label="Miss rate")
    for code,color in [("T0",INK),("T1",TEAL)]:
        t = policy["candidates"][code]["threshold"]
        ax.axvline(t,color=color,ls="--",label=f"{NAMES[int(code[1:])]}  {t:.3f}")
    ax.yaxis.set_major_formatter(PercentFormatter(1))
    ax.set(xlim=(.22,.62),ylim=(0,.5),xlabel="Threshold",ylabel="Share of probes")
    ax.legend(frameon=False,loc="upper right")
    ax.grid(axis="y",alpha=.18)
    export(fig, run/"tradeoff")

    table = rows(run/"results.csv")
    for prefix,names,title in [("T",NAMES,"Eight thresholds on the same scores"),("M",MATCHERS,"Identification by matching method")]:
        def series(split,metric):
            records = {r["policy"]:float(r[metric]) for r in table if r["split"]==split
                       and r["hands"]=="40" and r["device"]=="both"}
            return np.array([records[prefix+str(i)] for i in range(len(names))])
        fig = chart(title,"40 hands  /  Two devices  /  Blue = validation, green = test, dashed line = 2% target",7.6)
        y = np.arange(len(names))
        for j,(metric,heading) in enumerate([("dir","Correct identification rate"),("far","False accept rate")]):
            ax = fig.add_axes([.197+j*.415,.11,.345,.65])
            for split,offset,c in [("validation",-.205,BLUE),("test",.205,TEAL)]:
                vals = series(split,metric)
                ax.scatter(vals,y+offset,s=32,color=c,zorder=3)
                for i,v in enumerate(vals):
                    ax.text(.99, i+offset, f"{v*100:.2f}%", transform=ax.get_yaxis_transform(),
                            va="center",ha="right",fontsize=9,color=c)
            lo,hi = ax.get_xlim()
            ax.set_xlim(max(-.003,lo-(hi-lo)*.04),hi+(hi-lo)*.34)
            ticks = [tick for tick in ax.get_xticks() if lo<=tick<=min(hi,1.0)]
            ax.set_xticks(ticks)
            ax.set_title(heading,color=INK,pad=14)
            ax.set_yticks(y,[f"{prefix}{i}   {n}" for i,n in enumerate(names)] if j==0 else [])
            ax.invert_yaxis()
            ax.xaxis.set_major_formatter(PercentFormatter(1))
            ax.grid(axis="x",alpha=.16)
            ax.tick_params(length=0,pad=8)
            if j:
                ax.axvline(.02,ls="--",color=AMBER,lw=1,zorder=1)
        export(fig, run/("thresholds" if prefix=="T" else "matchers"))


if __name__ == "__main__":
    main()
