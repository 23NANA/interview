package interview.guide.modules.user.model;

import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

public record RegisterRequest(
  @NotBlank(message = "用户名不能为空")
  @Size(min = 3, max = 50, message = "用户名长度应为 3 到 50 个字符")
  @Pattern(regexp = "^[a-zA-Z0-9_\\-]+$", message = "用户名只能包含字母、数字、下划线和连字符")
  String username,

  @NotBlank(message = "邮箱不能为空")
  @Email(message = "邮箱格式不正确")
  @Size(max = 120, message = "邮箱长度不能超过 120 个字符")
  String email,

  @NotBlank(message = "密码不能为空")
  @Size(min = 8, max = 72, message = "密码长度应为 8 到 72 个字符")
  String password
) {
}
