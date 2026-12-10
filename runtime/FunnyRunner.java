import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.util.Arrays;

public final class FunnyRunner {
    private FunnyRunner() {
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            throw new IllegalArgumentException("usage: FunnyRunner className functionName [i:value|a:v1,v2,...]");
        }
        Class<?> module = Class.forName(args[0]);
        String functionName = args[1];
        Object[] values = new Object[args.length - 2];
        Class<?>[] parameterTypes = new Class<?>[values.length];
        for (int index = 0; index < values.length; index++) {
            String argument = args[index + 2];
            if (argument.startsWith("a:")) {
                String body = argument.substring(2);
                String[] parts = body.isEmpty() ? new String[0] : body.split(",");
                int[] data = new int[parts.length];
                for (int item = 0; item < parts.length; item++) {
                    data[item] = Integer.parseInt(parts[item]);
                }
                values[index] = ImmutableIntArray.of(data);
                parameterTypes[index] = ImmutableIntArray.class;
            } else {
                String body = argument.startsWith("i:") ? argument.substring(2) : argument;
                values[index] = Integer.valueOf(body);
                parameterTypes[index] = int.class;
            }
        }
        Method method = module.getMethod(functionName, parameterTypes);
        Object result;
        try {
            result = method.invoke(null, values);
        } catch (InvocationTargetException exception) {
            Throwable cause = exception.getCause();
            if (cause instanceof Exception) {
                throw (Exception) cause;
            }
            throw exception;
        }
        if (result instanceof int[]) {
            System.out.println(Arrays.toString((int[]) result));
        } else if (result instanceof ImmutableIntArray) {
            System.out.println(result.toString());
        } else {
            System.out.println(result);
        }
    }
}
