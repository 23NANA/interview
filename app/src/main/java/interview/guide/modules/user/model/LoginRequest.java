package interview.guide.modules.user.model;

import jakarta.validation.constraints.NotBlank;

public record LoginRequest(
  @NotBlank(message = "用户名或邮箱不能为空") String account,
  @NotBlank(message = "密码不能为空") String password
) {
}
