# Derive phase-gate y bands for the pseudocolor overlay, on the scale the
# panels actually plot.
#
#   Rscript fit_phase_bands.R <analysis dir> <config.yml>
#
# Why this exists: facspseudocolor's default negative_y_range and
# s_phase_y_range are expressed on the legacy normalized scale, while the
# panels plot background-subtracted signal plus a display offset. Drawn with
# the defaults the boxes land far below the data -- on one real experiment the
# low boxes started above the median of the EdU-negative population and the
# S boxes topped out at 38,000 while S-phase cells reached 300,000.
#
# This takes the split from the package's own per-acquisition fitted
# EdU-negative/positive boundary rather than a hand-picked number, and the
# outer limits from the plotted data. Print the lines, check they look right
# on the figure, then paste them into the config.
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
