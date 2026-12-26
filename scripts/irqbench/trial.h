/* Public known answers, no key or payload exported in the observation log. */
#define TRIALS 2048
volatile uint64_t sha_windows[TRIALS+1][2];

static bool trial(unsigned int n, bool aes)
{
    static const uint8_t input[1024] = { 0 };
    static const uint8_t digest[32] = { SHA_REFERENCE };
    static const uint8_t cipher[1024] = { AES_REFERENCE };
    static const uint8_t key[16] = { 0 };
    uint8_t iv[16] = { 0 };
    static uint8_t result[1024];
    TEE_Result rc = TEE_SUCCESS;

    memset(result, 0xa5, sizeof(result));
    sha_windows[n][0] = read_time();
    if (aes) {
        rc = crypto_cipher_init(paper_cipher, TEE_MODE_ENCRYPT, key, 16,
                                NULL, 0, iv, sizeof(iv));
        if (!rc) {
            rc = crypto_cipher_update(paper_cipher, TEE_MODE_ENCRYPT, true,
                                      input, sizeof(input), result);
            crypto_cipher_final(paper_cipher);
        }
    } else {
        rc = crypto_hash_init(paper_hash);
        if (!rc)
            rc = crypto_hash_update(paper_hash, input, sizeof(input));
        if (!rc)
            rc = crypto_hash_final(paper_hash, result, sizeof(digest));
    }
    sha_windows[n][1] = read_time();
    return !rc && !memcmp(result, aes ? cipher : digest,
                           aes ? sizeof(cipher) : sizeof(digest));
}
