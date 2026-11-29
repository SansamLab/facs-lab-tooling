# Derive explicit phase-gate y bands for the pseudocolor overlay, on the scale
# the panels actually plot.
#
#   Rscript fit_phase_bands.R <analysis dir> <config.yml>
#
# No longer needed for the ordinary case. facspseudocolor now splits the bands
# at each acquisition's own fitted EdU boundary by default
# (SansamLab/facspseudocolor#42, fixed by #47), so `show_phase_gates: true`
# lands on the data with nothing to paste.
#
# This remains useful when one shared band does not suit every acquisition in
# an experiment and you want to pin the ranges by hand. It prints the same
# quantities the package now derives -- the split from the per-acquisition
# fitted EdU-negative/positive boundary, the outer limits from the plotted
# data -- and warns when the boundary varies too much between acquisitions for
# a single shared band to fit. Paste the printed lines into the config as
# negative_y_range / s_phase_y_range; an explicit pair overrides the fitted
# split.
suppressMessages(library(facspseudocolor))

args <- commandArgs(TRUE)
if (length(args) < 2) stop("usage: fit_phase_bands.R <analysis dir> <config.yml>")
setwd(args[1])
analysis <- suppressWarnings(analyze_facs_experiment(read_facs_config(args[2])))

# The automatic display offset is the pooled raw G1 anchor rounded to the
# nearest power of ten.
anchors <- vapply(analysis$normalized_data, function(nd) nd$g1_anchor_target, numeric(1))
offset <- 10 ^ round(log10(median(anchors)))

boundary <- numeric(0); lows <- numeric(0); highs <- numeric(0)
for (nd in analysis$normalized_data) {
  d <- nd$data
  y <- d$target_bgsub + offset
  boundary <- c(boundary, median(d$edu_boundary_bgsub, na.rm = TRUE) + offset)
  lows  <- c(lows,  quantile(y, 0.001, na.rm = TRUE))
  highs <- c(highs, quantile(y, 0.999, na.rm = TRUE))
}

cut <- median(boundary)
cat(sprintf("display offset      : %g\n", offset))
cat(sprintf("fitted EdU boundary : %.0f   (per acquisition %.0f - %.0f)\n",
            cut, min(boundary), max(boundary)))
cat(sprintf("plotted y range     : %.0f - %.0f\n", min(lows), max(highs)))

spread <- (max(boundary) - min(boundary)) / cut
if (spread > 0.25) {
  cat("\nWARNING: the fitted boundary varies by more than 25% between\n")
  cat("         acquisitions, so one shared band will fit some panels badly.\n")
  cat("         Consider leaving show_phase_gates off for this experiment.\n")
}

cat("\n# add to the panels config, and set show_phase_gates: true\n")
cat(sprintf("negative_y_range: [%.0f, %.0f]\n", min(lows), cut))
cat(sprintf("s_phase_y_range: [%.0f, %.0f]\n", cut, max(highs)))
