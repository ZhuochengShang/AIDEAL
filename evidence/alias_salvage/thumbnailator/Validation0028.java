import java.awt.image.BufferedImage;
import net.coobird.thumbnailator.AidealAliases0028;
import net.coobird.thumbnailator.filters.ImageFilter;
import net.coobird.thumbnailator.util.ThumbnailatorUtils;
import net.coobird.thumbnailator.util.exif.ExifFilterUtils;
import net.coobird.thumbnailator.util.exif.Orientation;

public class Validation0028 {
    interface Action { void run() throws Exception; }
    static void require(boolean value, String message) { if (!value) throw new AssertionError(message); }
    static Throwable capture(Action action) {
        try { action.run(); return null; } catch (Throwable error) { return error; }
    }
    static void sameFailure(Throwable alias, Throwable direct) {
        require((alias == null) == (direct == null), "failure presence differs");
        if (alias != null) {
            require(alias.getClass().equals(direct.getClass()), "failure type differs");
            require(java.util.Objects.equals(alias.getMessage(), direct.getMessage()), "failure message differs");
        }
    }
    static void forwarding() {
        require(AidealAliases0028.isFormatTypeSupported("jpg", "JPEG") ==
                ThumbnailatorUtils.isSupportedOutputFormatType("jpg", "JPEG"), "format/type not forwarded");
        ImageFilter filter = AidealAliases0028.getOrientationFilter(Orientation.RIGHT_TOP);
        require(filter.getClass().equals(
                ExifFilterUtils.getFilterForOrientation(Orientation.RIGHT_TOP).getClass()),
                "orientation not forwarded");
        System.out.println("AIDEAL_FORWARDING_PASS");
    }
    static void output() {
        for (String[] pair : new String[][] {{"jpg", "JPEG"}, {"png", "PNG"}, {"x", "y"}}) {
            require(AidealAliases0028.isFormatTypeSupported(pair[0], pair[1]) ==
                    ThumbnailatorUtils.isSupportedOutputFormatType(pair[0], pair[1]), "format/type differs");
        }
        BufferedImage input = new BufferedImage(2, 3, BufferedImage.TYPE_INT_ARGB);
        ImageFilter alias = AidealAliases0028.getOrientationFilter(Orientation.RIGHT_TOP);
        ImageFilter direct = ExifFilterUtils.getFilterForOrientation(Orientation.RIGHT_TOP);
        BufferedImage a = alias.apply(input);
        BufferedImage d = direct.apply(input);
        require(a.getWidth() == d.getWidth() && a.getHeight() == d.getHeight(), "filtered size differs");
        System.out.println("AIDEAL_OUTPUT_PASS");
    }
    static void error() {
        sameFailure(capture(() -> AidealAliases0028.isFormatTypeSupported(null, null)),
                    capture(() -> ThumbnailatorUtils.isSupportedOutputFormatType(null, null)));
        sameFailure(capture(() -> AidealAliases0028.getOrientationFilter(null)),
                    capture(() -> ExifFilterUtils.getFilterForOrientation(null)));
        System.out.println("AIDEAL_ERROR_PASS");
    }
    static void smoke() {
        require(AidealAliases0028.getOrientationFilter(Orientation.TOP_LEFT) != null, "filter missing");
        AidealAliases0028.isFormatTypeSupported("png", "PNG");
        System.out.println("AIDEAL_SMOKE_PASS");
    }
    public static void main(String[] args) {
        if (args.length != 1) throw new IllegalArgumentException("mode required");
        if ("forwarding".equals(args[0])) forwarding();
        else if ("output".equals(args[0])) output();
        else if ("error".equals(args[0])) error();
        else if ("smoke".equals(args[0])) smoke();
        else throw new IllegalArgumentException("unknown mode");
    }
}
