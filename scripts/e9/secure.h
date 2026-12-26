/* Only for the separate fixed-work PTA control. The provider computes a
 * public 1 KiB test vector. No key, message or digest enters the trace. */
#define TRIALS 2048
volatile uint64_t sha_windows[TRIALS+1][2];

static bool sha_trial(unsigned int n)
{
    static const uint8_t input[1024] = { 0 };
    static const uint8_t expected[32] = { REFERENCE_DIGEST };
    uint8_t result[32] = { 0 };
    TEE_Result rc = TEE_SUCCESS;

    sha_windows[n][0] = read_time();
    rc = crypto_hash_init(paper_hash);
    if (!rc)
        rc = crypto_hash_update(paper_hash, input, sizeof(input));
    if (!rc)
        rc = crypto_hash_final(paper_hash, result, sizeof(result));
    sha_windows[n][1] = read_time();
    return !rc && !memcmp(result,expected,sizeof(result));
}
