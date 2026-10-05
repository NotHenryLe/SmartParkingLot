using System;

namespace SmartParkingSim.Core
{
    /// <summary>
    /// RFC 9562 UUIDv7 — the idempotency key every payload carries.
    ///
    /// Formatted straight to a string rather than built through System.Guid.
    /// Guid stores its first three fields little-endian on x86, so
    /// `new Guid(bytes).ToString()` reorders the first eight characters and
    /// silently destroys the time ordering that makes v7 worth using. The bug
    /// is invisible until someone sorts by id.
    /// </summary>
    public static class Uuid7
    {
        [ThreadStatic] private static Random _random;

        private static Random Rng => _random ??= new Random(Guid.NewGuid().GetHashCode());

        /// <summary>
        /// Layout: 48-bit unix_ts_ms | 4-bit version | 12-bit rand_a
        ///         | 2-bit variant | 62-bit rand_b
        /// </summary>
        public static string NewString()
        {
            long ms = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
            var b = new byte[16];

            b[0] = (byte)(ms >> 40);
            b[1] = (byte)(ms >> 32);
            b[2] = (byte)(ms >> 24);
            b[3] = (byte)(ms >> 16);
            b[4] = (byte)(ms >> 8);
            b[5] = (byte)ms;

            var tail = new byte[10];
            Rng.NextBytes(tail);
            Array.Copy(tail, 0, b, 6, 10);

            b[6] = (byte)(0x70 | (b[6] & 0x0F));  // version 7
            b[8] = (byte)(0x80 | (b[8] & 0x3F));  // variant 10xx

            return string.Concat(
                Hex(b, 0, 4), "-", Hex(b, 4, 2), "-", Hex(b, 6, 2), "-",
                Hex(b, 8, 2), "-", Hex(b, 10, 6));
        }

        private static string Hex(byte[] source, int offset, int count)
        {
            var chars = new char[count * 2];
            for (int i = 0; i < count; i++)
            {
                byte value = source[offset + i];
                chars[i * 2] = Nibble(value >> 4);
                chars[i * 2 + 1] = Nibble(value & 0x0F);
            }
            return new string(chars);
        }

        private static char Nibble(int value) =>
            (char)(value < 10 ? '0' + value : 'a' + (value - 10));
    }
}
