import java.awt.image.BufferedImage;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import javax.imageio.ImageIO;
import net.coobird.thumbnailator.AidealAliases0026;
import net.coobird.thumbnailator.tasks.io.InputStreamImageSource;
import net.coobird.thumbnailator.tasks.io.OutputStreamImageSink;

public class Validation0026 {
    interface Action { void run() throws Exception; }
    static void require(boolean value, String message) {
        if (!value) throw new AssertionError(message);
    }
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
    static byte[] imageBytes() throws Exception {
        BufferedImage image = new BufferedImage(2, 2, BufferedImage.TYPE_INT_ARGB);
        image.setRGB(0, 0, 0xff336699);
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        ImageIO.write(image, "png", out);
        return out.toByteArray();
    }
    static void forwarding() {
        ByteArrayInputStream aliasIn = new ByteArrayInputStream(new byte[] {1});
        ByteArrayInputStream directIn = new ByteArrayInputStream(new byte[] {1});
        InputStreamImageSource aliasSource = AidealAliases0026.fromStream(aliasIn);
        InputStreamImageSource directSource = new InputStreamImageSource(directIn);
        require(aliasSource.getSource().getClass().equals(directSource.getSource().getClass()),
                "input stream wrapper differs");
        try {
            require(aliasSource.getSource().available() == directSource.getSource().available(),
                    "input stream state differs");
        } catch (java.io.IOException error) {
            throw new AssertionError(error);
        }
        ByteArrayOutputStream aliasOut = new ByteArrayOutputStream();
        ByteArrayOutputStream directOut = new ByteArrayOutputStream();
        OutputStreamImageSink aliasSink = AidealAliases0026.toStream(aliasOut);
        OutputStreamImageSink directSink = new OutputStreamImageSink(directOut);
        require(aliasSink.getSink().getClass().equals(directSink.getSink().getClass()),
                "output stream wrapper differs");
        System.out.println("AIDEAL_FORWARDING_PASS");
    }
    static void output() throws Exception {
        byte[] bytes = imageBytes();
        BufferedImage alias = AidealAliases0026.fromStream(new ByteArrayInputStream(bytes)).read();
        BufferedImage direct = new InputStreamImageSource(new ByteArrayInputStream(bytes)).read();
        require(alias.getWidth() == direct.getWidth() && alias.getHeight() == direct.getHeight(),
                "decoded dimensions differ");
        require(alias.getRGB(0, 0) == direct.getRGB(0, 0), "decoded pixels differ");
        ByteArrayOutputStream aliasOut = new ByteArrayOutputStream();
        ByteArrayOutputStream directOut = new ByteArrayOutputStream();
        OutputStreamImageSink aliasSink = AidealAliases0026.toStream(aliasOut);
        OutputStreamImageSink directSink = new OutputStreamImageSink(directOut);
        require(aliasSink.getClass().equals(directSink.getClass()), "sink type differs");
        require(aliasSink.getSink() == aliasOut && directSink.getSink() == directOut, "sink output differs");
        System.out.println("AIDEAL_OUTPUT_PASS");
    }
    static void error() {
        sameFailure(capture(() -> AidealAliases0026.fromStream(null).read()),
                    capture(() -> new InputStreamImageSource(null).read()));
        BufferedImage image = new BufferedImage(1, 1, BufferedImage.TYPE_INT_ARGB);
        sameFailure(capture(() -> AidealAliases0026.toStream(null).write(image)),
                    capture(() -> new OutputStreamImageSink(null).write(image)));
        System.out.println("AIDEAL_ERROR_PASS");
    }
    static void smoke() {
        require(AidealAliases0026.fromStream(new ByteArrayInputStream(new byte[0])) != null, "source missing");
        require(AidealAliases0026.toStream(new ByteArrayOutputStream()) != null, "sink missing");
        System.out.println("AIDEAL_SMOKE_PASS");
    }
    public static void main(String[] args) throws Exception {
        if (args.length != 1) throw new IllegalArgumentException("mode required");
        if ("forwarding".equals(args[0])) forwarding();
        else if ("output".equals(args[0])) output();
        else if ("error".equals(args[0])) error();
        else if ("smoke".equals(args[0])) smoke();
        else throw new IllegalArgumentException("unknown mode");
    }
}
