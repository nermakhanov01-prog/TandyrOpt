export const CREDIT_POLICIES: Record<string, [string, string]> = {
  WARN_ONLY: ["Только предупреждать", "Тек ескерту"],
  REQUIRE_MANAGER_APPROVAL: ["Требовать одобрения", "Мақұлдауды талап ету"],
  BLOCK_ORDER: ["Блокировать заказ", "Тапсырысты бұғаттау"],
};

export const RETURN_POLICIES: Record<string, [string, string]> = {
  AUTO_ON_DELIVERY: ["Автоматически при доставке", "Жеткізу кезінде автоматты"],
  APPROVAL_REQUIRED: ["После одобрения", "Мақұлдағаннан кейін"],
  NO_FINANCIAL_RETURN: ["Без финансового зачёта", "Қаржылық есепсіз"],
};
