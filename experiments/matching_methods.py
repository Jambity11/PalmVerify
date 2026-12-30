"""Threshold and template baselines. Every fit receives training or validation data only."""
import numpy as np
from scipy.optimize import brentq, linear_sum_assignment
from scipy.special import expit
from sklearn.cluster import DBSCAN, KMeans
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.mixture import GaussianMixture
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

from palmverify.matching import sample_similarities, template_penalties

TARGET = 0.02
SEED = 42


def far_threshold(scores, target=TARGET):
    """Midpoint below the last allowed impostor, keeping tied groups together."""
    ordered = np.sort(np.asarray(scores, dtype=np.float64))[::-1]
    i = int(target * len(ordered))
    if i and ordered[i-1] > ordered[i]:
        return float((ordered[i-1] + ordered[i]) / 2)
    return float(np.nextafter(ordered[i], np.inf))


def curve(scores, enrolled, exact):
    # Count crops that failed in end-to-end denominators; never accept a failed crop.
    valid = np.isfinite(scores)
    thresholds = np.unique(scores[valid])
    thresholds = np.r_[thresholds, np.nextafter(thresholds[-1], np.inf)]
    def counts(mask):
        a = np.sort(scores[mask & valid])
        return len(a) - np.searchsorted(a, thresholds)
    correct, wrong, false = counts(exact), counts(enrolled & ~exact), counts(~enrolled)
    return thresholds, correct, wrong, false


def threshold_candidates(scores, enrolled, exact, baseline):
    thresholds, hits, errors, false = curve(scores, enrolled, exact)
    miss, far = 1 - hits/enrolled.sum(), false/(~enrolled).sum()
    x = scores[np.isfinite(scores)].reshape(-1, 1)
    km = KMeans(2, n_init=20, random_state=SEED).fit(x)
    centers = np.sort(km.cluster_centers_.ravel())
    gmm = GaussianMixture(2, n_init=10, random_state=SEED).fit(x)
    order = np.argsort(gmm.means_.ravel())
    mu = gmm.means_.ravel()[order]
    var = gmm.covariances_.ravel()[order]
    weight = gmm.weights_[order]
    def difference(z):
        ll = np.log(weight) - 0.5 * (np.log(var) + (z-mu)**2 / var)
        return ll[0] - ll[1]
    crossing = brentq(difference, *mu)
    hist, edges = np.histogram(x, bins=256, range=(-1, 1))
    p = hist.cumsum()[:-1]/hist.sum()
    moment = np.cumsum(hist * (edges[1:] + edges[:-1])/2)/hist.sum()
    between = (moment[-1]*p - moment[:-1])**2 / np.maximum(p*(1-p), 1e-12)
    def best(loss):
        return float(thresholds[np.lexsort((errors, false, np.round(loss, 12)))[0]])
    return {
        "T0": baseline,
        "T1": far_threshold(scores[(~enrolled) & np.isfinite(scores)]),
        "T2": best((miss + far)/2),
        "T3": best(enrolled.sum() - hits + false),
        "T4": float(centers.mean()),
        "T5": float(crossing),
        "T6": float(edges[1 + np.argmax(between)]),
        "T7": best(abs(miss - far)),
    }, {"kmeans_centers": centers.tolist(), "gmm_mean": mu.tolist(),
        "gmm_variance": var.tolist(), "gmm_weight": weight.tolist()}


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-8)


def clustered(samples):
    # Map clusters back to hand labels using enrollment votes only.
    points = samples.reshape(-1, samples.shape[-1])
    seeds = unit(samples.mean(axis=1))
    count = len(seeds)
    km = KMeans(count, init=seeds, n_init=1, random_state=SEED).fit(points)
    votes = np.eye(count)[km.labels_].reshape(count, 3, count).sum(1)
    _, cols = linear_sum_assignment(-votes)
    centers = unit(km.cluster_centers_[cols])
    # A pure, non-noise DBSCAN cluster may refine a centroid; ambiguous clusters
    # and isolated points retain their supervised centroid.
    labels = DBSCAN(eps=.50, min_samples=2, metric="cosine").fit_predict(points)
    density = seeds.copy()
    for group in set(labels) - {-1}:
        indices = np.where(labels == group)[0]
        hands = np.unique(indices//3)
        if len(hands) == 1:
            density[hands[0]] = unit(points[indices].mean(0))
    return centers, density


def score_methods(samples, quality, probes, probe_quality):
    """Matrices are query by hand. Only winner confidence is used for rejection."""
    n = len(samples)
    templates = unit(samples.mean(1))
    base = np.clip(probes @ templates.T, -1, 1)
    per = sample_similarities(probes, samples.reshape(n*3, -1)).reshape(-1, n, 3)
    sorted_scores = np.sort(per, axis=2)
    top = base.argmax(1)
    i = np.arange(len(probes))
    high = base[i, top]
    rest = np.sort(base, axis=1)[:, :-1]
    second, mean, std = rest[:, -1], rest.mean(1), rest.std(1)
    gap = high-second
    consistency = ((samples @ samples.transpose(0, 2, 1)).sum((1, 2)) - 3)/6
    features = np.column_stack([high, second, gap, mean, std, consistency[top],
                                probe_quality, sorted_scores[i, top]])
    # Personal score adjustment penalizes hands that resemble many other templates.
    penalty = template_penalties(templates)
    km, density = clustered(samples)
    # Three nearest enrollment shots: vote count, then best similarity on ties.
    ids = np.argsort(-per.reshape(len(probes), -1), axis=1)[:, :3]//3
    votes = np.eye(n)[ids].sum(1)
    knn = (votes + (per.max(2)+1)*.25) / 3.5
    methods = {
        "M0": base,
        "M1": sorted_scores[:, :, -1],
        "M2": sorted_scores[:, :, 1:].mean(2),
        "M3": (top, high + .5*gap),
        "M4": (top, (high-mean)/np.maximum(std, 1e-5)),
        "M6": per.mean(2),
        "M7": probes @ unit((samples*quality[:, :, None]).sum(1)).T,
        "M8": base - penalty[None, :],
        "M11": knn,
        "M12": probes @ km.T,
        "M13": probes @ density.T,
    }
    result = {}
    for name, values in methods.items():
        if isinstance(values, tuple):
            rank, confidence = values
        else:
            rank = values.argmax(1)
            confidence = values[i, rank]
        result[name] = rank, confidence.astype(np.float64)
    return result, features


def classifiers(x, y):
    return {
        "M5": make_pipeline(StandardScaler(), LogisticRegression(C=1, max_iter=1000)).fit(x, y),
        "M9": make_pipeline(StandardScaler(), SVC(kernel="rbf", C=1)).fit(x, y),
        "M10": RandomForestClassifier(n_estimators=200, min_samples_leaf=4, random_state=SEED).fit(x, y),
    }


def learned_scores(model, features):
    if hasattr(model, "decision_function"):
        return expit(model.decision_function(features))
    return model.predict_proba(features)[:, 1]
