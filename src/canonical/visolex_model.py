"""Load official normalization weights and reproduce the ViSoLex demo on CPU/GPU.

Never import demo.py/app.py: they contain interactive execution/GPT fallback.
Only the two pure decoding functions are extracted from the pinned demo AST.
"""
from __future__ import annotations

import ast
import logging
import sys


class ViSoLexModel:
    def __init__(self, repo, checkpoint, device="cpu"):
        import torch
        import numpy as np

        sys.path.insert(0, str(repo.resolve()))
        from arguments import parse_arguments
        from framework_components.student import Student
        from utils import get_tokenizer, delete_special_tokens, post_process

        old_argv = sys.argv
        try:
            sys.argv = ["visolex-m10b"]
            args = parse_arguments()
        finally:
            sys.argv = old_argv
        args.student_name = "visobert"
        args.device = device
        args.n_gpu = torch.cuda.device_count() if device == "cuda" else 0
        args.lower_case = args.hard_student_rule = args.soft_labels = True
        args.append_n_mask = args.nsw_detect = True
        args.remove_accents = False
        args.rm_accent_ratio = 0.0
        args.topk = 1
        torch.manual_seed(args.seed)
        np.random.seed(args.seed)
        # Official state_dict format; reject base-only ViSoBERT weights.
        state = torch.load(checkpoint, map_location="cpu", weights_only=True)
        for prefix in ("visobert.", "cls.", "mask_n_predictor.", "nsw_detector."):
            if not any(key.startswith(prefix) for key in state):
                raise ValueError(f"Not trained ViSoLex normalization weights: missing {prefix}")
        self.tokenizer = get_tokenizer("visobert")
        self.student = Student(args, tokenizer=self.tokenizer, logger=logging.getLogger("visolex-m10b"))
        # Equivalent to Student.load, with safe weights-only loading and CPU map.
        self.student.trainer.model.load_state_dict(state, strict=True)
        del state
        self.student.trainer.model.eval()
        self.device = device
        self.args = vars(args)
        tree = ast.parse((repo / "demo.py").read_text(encoding="utf-8"))
        functions = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                     and n.name in {"nsw_detection", "lexnorm"}]
        if len(functions) != 2:
            raise ValueError("Official demo decoding functions not found")
        namespace = {"delete_special_tokens": delete_special_tokens, "post_process": post_process}
        exec(compile(ast.Module(body=functions, type_ignores=[]), "official_demo_decoding", "exec"), namespace)
        self.decode = namespace["lexnorm"]

    def __call__(self, raw_text):
        import torch
        from utils import add_special_token

        # Pass ORIGINAL Raw text verbatim. No lower/strip/normalization operation.
        if self.device == "cuda":
            output = self.student.inference(user_input=raw_text)
        else:
            # Upstream trainer_methods.inference initializes these tensors only
            # inside `if use_gpu`. Same math, with tensors initialized on CPU.
            inputs = self.tokenizer(raw_text, return_tensors="pt")
            source_tokens = self.tokenizer.tokenize(raw_text)
            add_special_token(source_tokens)
            with torch.inference_mode():
                _, logits, _ = self.student.trainer.model(inputs.input_ids, inputs.attention_mask)
                proba, pred = torch.sort(torch.softmax(logits["logits_norm"], dim=-1), descending=True)
                output = {"source_tokens": source_tokens,
                          "pred": pred[:, :, :1].squeeze().tolist(),
                          "proba": proba[:, :, :1].squeeze().tolist(),
                          "is_nsw": torch.argmax(logits["logits_nsw_detection"], dim=-1).squeeze().tolist()}
        if not all(len(output[k]) == len(output["source_tokens"]) for k in ("pred", "proba", "is_nsw")):
            raise ValueError("Unexpected token/output alignment")
        spans, prediction = self.decode(output, self.tokenizer)
        for span in spans:
            # Official demo offsets refer to reconstructed tokenizer text, not
            # the original Raw string. Do not misrepresent them as Raw offsets.
            span["offset_basis"] = "official_demo_reconstructed_tokenizer_text"
            span["confidence_type"] = "normalization_token_softmax_top1_rounded_4dp"
        return prediction, spans
