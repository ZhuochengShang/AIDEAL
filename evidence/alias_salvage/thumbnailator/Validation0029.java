import net.coobird.thumbnailator.AidealAliases0029;
import net.coobird.thumbnailator.util.exif.IfdType;
import net.coobird.thumbnailator.util.exif.Orientation;

public class Validation0029 {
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
        require(AidealAliases0029.getIfdTypeSize(IfdType.SHORT) == IfdType.SHORT.size(), "type not forwarded");
        require(AidealAliases0029.findIfdType(IfdType.LONG.value()) == IfdType.LONG, "value not forwarded");
        require(AidealAliases0029.findOrientation(1) == Orientation.TOP_LEFT, "orientation not forwarded");
        System.out.println("AIDEAL_FORWARDING_PASS");
    }
    static void output() {
        for (IfdType type : IfdType.values()) {
            require(AidealAliases0029.getIfdTypeSize(type) == type.size(), "size differs");
            require(AidealAliases0029.getIfdTypeValue(type) == type.value(), "value differs");
            require(AidealAliases0029.findIfdType(type.value()) == IfdType.typeOf(type.value()), "typeOf differs");
        }
        for (int value = 1; value <= 8; value++) {
            require(AidealAliases0029.findOrientation(value) == Orientation.typeOf(value), "orientation differs");
        }
        System.out.println("AIDEAL_OUTPUT_PASS");
    }
    static void error() {
        sameFailure(capture(() -> AidealAliases0029.getIfdTypeSize(null)),
                    capture(() -> ((IfdType) null).size()));
        sameFailure(capture(() -> AidealAliases0029.getIfdTypeValue(null)),
                    capture(() -> ((IfdType) null).value()));
        sameFailure(capture(() -> AidealAliases0029.findIfdType(-999)),
                    capture(() -> IfdType.typeOf(-999)));
        sameFailure(capture(() -> AidealAliases0029.findOrientation(-999)),
                    capture(() -> Orientation.typeOf(-999)));
        System.out.println("AIDEAL_ERROR_PASS");
    }
    static void smoke() {
        require(AidealAliases0029.getIfdTypeSize(IfdType.BYTE) > 0, "size missing");
        require(AidealAliases0029.findOrientation(1) != null, "orientation missing");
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
