/* Included only in the separate paper test PTA. No keys or guest pointers
 * are exported. Version 2 snapshot is read by the host using the ELF symbol. */
#include <crypto/crypto.h>
#include <tee_api_defines.h>
volatile uint64_t paper_v2[12] = { 2 };
static void *paper_hash;
static void *paper_cipher;

static TEE_Result paper_prepare(void)
{
    TEE_Result rc = TEE_SUCCESS;

    if (!paper_hash)
        rc = crypto_hash_alloc_ctx(&paper_hash, TEE_ALG_SHA256);
    if (!rc && !paper_cipher)
        rc = crypto_cipher_alloc_ctx(&paper_cipher, TEE_ALG_AES_ECB_NOPAD);
    return rc;
}

/* SHA-256("abc") and AES-128 zero-key zero-block known answers. */
static void paper_crypto(void)
{
    static const uint8_t sha[32] = {
        0xba,0x78,0x16,0xbf,0x8f,0x01,0xcf,0xea,0x41,0x41,0x40,0xde,0x5d,0xae,0x22,0x23,
        0xb0,0x03,0x61,0xa3,0x96,0x17,0x7a,0x9c,0xb4,0x10,0xff,0x61,0xf2,0x00,0x15,0xad
    };
    static const uint8_t aes[16] = {
        0x66,0xe9,0x4b,0xd4,0xef,0x8a,0x2c,0x3b,0x88,0x4c,0xfa,0x59,0xca,0x34,0x2b,0x2e
    };
    static const uint8_t zero[16];
    uint8_t out[32] = { 0 };
    uint64_t diff = 0;

    /* Keep fixed patterns in callee-saved registers during an interruptible loop. */
    asm volatile("li s2, 0x513579bd\nli s3, 0x2468ace0\n"
                 "li t0, 2048\n1: addi t0,t0,-1\nbnez t0,1b\n"
                 "li t0,0x513579bd\nxor s2,s2,t0\n"
                 "li t0,0x2468ace0\nxor s3,s3,t0\nor %0,s2,s3"
                 : "=r"(diff) :: "s2", "s3", "t0", "memory");
    if (diff)
        paper_v2[9]++;
    if (crypto_hash_init(paper_hash) ||
        crypto_hash_update(paper_hash, (const uint8_t *)"abc", 3) ||
        crypto_hash_final(paper_hash, out, 32) || memcmp(out, sha, 32))
        paper_v2[7]++;
    if (crypto_cipher_init(paper_cipher, TEE_MODE_ENCRYPT, zero, 16,
                           NULL, 0, NULL, 0) ||
        crypto_cipher_update(paper_cipher, TEE_MODE_ENCRYPT, true, zero, 16, out) ||
        memcmp(out, aes, 16))
        paper_v2[8]++;
    crypto_cipher_final(paper_cipher);
    paper_v2[6]++;
}
