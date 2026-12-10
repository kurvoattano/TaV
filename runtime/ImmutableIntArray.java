import java.util.Arrays;

public final class ImmutableIntArray {
    private final int[] data;

    private ImmutableIntArray(int[] data) {
        this.data = data;
    }

    public int length() {
        return data.length;
    }

    public int get(int index) {
        return data[index];
    }

    public ImmutableIntArray with(int index, int value) {
        if (index < 0) {
            throw new ArrayIndexOutOfBoundsException(index);
        }
        if (index == Integer.MAX_VALUE) {
            throw new ArrayIndexOutOfBoundsException(index);
        }
        int newLength = Math.max(data.length, index + 1);
        int[] copy = Arrays.copyOf(data, newLength);
        copy[index] = value;
        return new ImmutableIntArray(copy);
    }

    public static ImmutableIntArray of(int... values) {
        return new ImmutableIntArray(Arrays.copyOf(values, values.length));
    }

    public static ImmutableIntArray copyOf(int[] source) {
        return new ImmutableIntArray(Arrays.copyOf(source, source.length));
    }

    public int[] toArray() {
        return Arrays.copyOf(data, data.length);
    }

    @Override
    public String toString() {
        return Arrays.toString(data);
    }
}
