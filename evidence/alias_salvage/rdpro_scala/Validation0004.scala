import java.awt.geom.AffineTransform
import edu.ucr.cs.bdlab.beast.geolite.RasterMetadata
import edu.ucr.cs.bdlab.raptor.AidealScalaAliases0004

object Validation0004 {
  private def requireValue(value: Boolean, message: String): Unit =
    if (!value) throw new AssertionError(message)

  private def metadata(): RasterMetadata =
    new RasterMetadata(2, 3, 12, 23, 4, 6, 4326, new AffineTransform())

  private final class ObservedMetadata extends RasterMetadata(
      2, 3, 12, 23, 4, 6, 4326, new AffineTransform()) {
    var widthCalls = 0
    var heightCalls = 0
    var tileCalls = 0
    override def rasterWidth: Int = { widthCalls += 1; 101 }
    override def rasterHeight: Int = { heightCalls += 1; 202 }
    override def numTiles: Int = { tileCalls += 1; 303 }
  }

  private final class RejectingMetadata extends RasterMetadata(
      2, 3, 12, 23, 4, 6, 4326, new AffineTransform()) {
    override def rasterWidth: Int = throw new IllegalStateException("aideal-width-sentinel")
    override def rasterHeight: Int = throw new IllegalStateException("aideal-height-sentinel")
    override def numTiles: Int = throw new IllegalStateException("aideal-tiles-sentinel")
  }

  private def capture(call: () => Int): Throwable = {
    var captured: Throwable = null
    try call() catch { case error: Throwable => captured = error }
    if (captured == null) throw new AssertionError("expected failure")
    captured
  }

  private def sameFailure(alias: Throwable, direct: Throwable): Unit = {
    requireValue(alias.getClass == direct.getClass, "failure type differs")
    requireValue(alias.getMessage == direct.getMessage, "failure message differs")
  }

  private def forwarding(): Unit = {
    val meta = new ObservedMetadata()
    requireValue(AidealScalaAliases0004.getRasterWidth(meta) == 101, "width result differs")
    requireValue(AidealScalaAliases0004.getRasterHeight(meta) == 202, "height result differs")
    requireValue(AidealScalaAliases0004.getTotalTiles(meta) == 303, "tile result differs")
    requireValue(meta.widthCalls == 1 && meta.heightCalls == 1 && meta.tileCalls == 1,
      "alias did not invoke each exact virtual method once")
    println("AIDEAL_FORWARDING_PASS")
  }

  private def output(): Unit = {
    val meta = metadata()
    requireValue(AidealScalaAliases0004.getRasterWidth(meta) == meta.rasterWidth,
      "width output differs")
    requireValue(AidealScalaAliases0004.getRasterHeight(meta) == meta.rasterHeight,
      "height output differs")
    requireValue(AidealScalaAliases0004.getTotalTiles(meta) == meta.numTiles,
      "tile output differs")
    requireValue((meta.rasterWidth, meta.rasterHeight, meta.numTiles) == (10, 20, 12),
      "unexpected control values")
    println("AIDEAL_OUTPUT_PASS")
  }

  private def error(): Unit = {
    val meta = new RejectingMetadata()
    sameFailure(capture(() => AidealScalaAliases0004.getRasterWidth(meta)),
      capture(() => meta.rasterWidth))
    sameFailure(capture(() => AidealScalaAliases0004.getRasterHeight(meta)),
      capture(() => meta.rasterHeight))
    sameFailure(capture(() => AidealScalaAliases0004.getTotalTiles(meta)),
      capture(() => meta.numTiles))
    println("AIDEAL_ERROR_PASS")
  }

  private def smoke(): Unit = {
    val meta = metadata()
    requireValue(AidealScalaAliases0004.getRasterWidth(meta) > 0, "width smoke failed")
    requireValue(AidealScalaAliases0004.getRasterHeight(meta) > 0, "height smoke failed")
    requireValue(AidealScalaAliases0004.getTotalTiles(meta) > 0, "tile smoke failed")
    println("AIDEAL_SMOKE_PASS")
  }

  def main(args: Array[String]): Unit = args.headOption match {
    case Some("forwarding") => forwarding()
    case Some("output") => output()
    case Some("error") => error()
    case Some("smoke") => smoke()
    case _ => throw new IllegalArgumentException("mode required")
  }
}
