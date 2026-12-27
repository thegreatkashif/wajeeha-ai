// Private, native-endian pipe protocol. Only model weights survive between calls.
#include <iostream>
#include "omnivoice.h"
#include "audio-io.h"
#include "rvq-file.h"

static bool request(ov_context *model) {
    // Language (0 mixed, 1 English, 2 Urdu), then three byte lengths.
    uint32_t h[4];
    if (!std::cin.read(reinterpret_cast<char *>(h), sizeof h)) return false;
    if (h[0] > 2 || h[1] > 65536 || h[2] > 8192 || h[3] > 65536) return false;
    std::string text(h[1], 0), caption(h[2], 0);
    std::vector<uint8_t> codes(h[3]);
    if (!std::cin.read(&text[0], h[1]) || !std::cin.read(&caption[0], h[2]) ||
        !std::cin.read(reinterpret_cast<char *>(codes.data()), h[3])) return false;

    ov_tts_params p;
    ov_tts_default_params(&p);
    std::vector<int32_t> tokens;
    if (!rvq_read_buf(codes.data(), codes.size(), ov_num_codebooks(model), 11, tokens, &p.ref_T))
        return false;
    p.text = text.c_str();
    p.lang = h[0] == 1 ? "en" : h[0] == 2 ? "ur" : "";
    p.ref_text = caption.c_str();
    p.ref_audio_tokens = tokens.data();
    p.mg_seed = 42;
    p.mg_num_step = h[0] == 1 ? 8 : 12;
    ov_audio audio = {};
    if (ov_synthesize(model, &p, &audio) != OV_STATUS_OK) return false;
    auto wav = audio_encode_wav(audio.samples, audio.n_samples, audio.sample_rate);
    ov_audio_free(&audio);
    if (wav.size() > 32 * 1024 * 1024) return false;
    uint32_t size = static_cast<uint32_t>(wav.size());
    std::cout.write(reinterpret_cast<char *>(&size), sizeof size);
    std::cout.write(wav.data(), size).flush();
    return std::cout.good();
}

int main(int argc, char **argv) {
    if (argc != 4) return 1;
    ov_init_params init;
    ov_init_default_params(&init);
    init.model_path = argv[1];
    init.codec_path = argv[2];
    init.device = argv[3];
    init.use_fa = false;
    auto model = ov_init(&init);
    if (!model) return 1;
    while (request(model)) {}
    ov_free(model);
}
