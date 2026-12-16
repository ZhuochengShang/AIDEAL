import java.awt.image.BufferedImage;
import java.util.List;
import net.coobird.thumbnailator.AidealAliases0027;
import net.coobird.thumbnailator.util.BufferedImages;
import net.coobird.thumbnailator.util.ThumbnailatorUtils;

public class Validation0027 {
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
    static BufferedImage image() {
        BufferedImage image = new BufferedImage(2, 2, BufferedImage.TYPE_INT_ARGB);
        image.setRGB(0, 0, 0xff123456);
        return image;
    }
    static void forwarding() {
        BufferedImage input = image();
        BufferedImage result = AidealAliases0027.copyImage(input, BufferedImage.TYPE_INT_RGB);
        require(result != input, "copy returned input object");
        require(AidealAliases0027.isFormatSupported("png") ==
                ThumbnailatorUtils.isSupportedOutputFormat("png"), "format argument not forwarded");
        System.out.println("AIDEAL_FORWARDING_PASS");
    }
    static void output() {
        BufferedImage input = image();
        BufferedImage alias = AidealAliases0027.copyImage(input, BufferedImage.TYPE_INT_RGB);
        BufferedImage direct = BufferedImages.copy(input, BufferedImage.TYPE_INT_RGB);
        require(alias.getType() == direct.getType(), "image type differs");
        require(alias.getRGB(0, 0) == direct.getRGB(0, 0), "image pixel differs");
        List<String> aliasFormats = AidealAliases0027.listSupportedFormats();
        List<String> directFormats = ThumbnailatorUtils.getSupportedOutputFormats();
        require(aliasFormats.equals(directFormats), "format list differs");
        for (String format : new String[] {"png", "jpg", "not-a-format"}) {
            require(AidealAliases0027.isFormatSupported(format) ==
                    ThumbnailatorUtils.isSupportedOutputFormat(format), "format result differs");
        }
        System.out.println("AIDEAL_OUTPUT_PASS");
    }
    static void error() {
        sameFailure(capture(() -> AidealAliases0027.copyImage(null, BufferedImage.TYPE_INT_RGB)),
                    capture(() -> BufferedImages.copy(null, BufferedImage.TYPE_INT_RGB)));
        sameFailure(capture(() -> AidealAliases0027.isFormatSupported(null)),
                    capture(() -> ThumbnailatorUtils.isSupportedOutputFormat(null)));
        sameFailure(capture(() -> AidealAliases0027.listSupportedFormats()),
                    capture(() -> ThumbnailatorUtils.getSupportedOutputFormats()));
        System.out.println("AIDEAL_ERROR_PASS");
    }
    static void smoke() {
        require(AidealAliases0027.copyImage(image(), BufferedImage.TYPE_INT_ARGB) != null, "copy missing");
        require(AidealAliases0027.listSupportedFormats() != null, "formats missing");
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
