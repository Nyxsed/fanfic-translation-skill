-- Заменяет горизонтальную линию (* * *) на видимый абзац "* * *" в FB2.
-- Без фильтра Pandoc пишет в FB2 пустую строку (<empty-line/>), и разделитель сцен пропадает.
function HorizontalRule()
  if FORMAT:match('fb2') then
    return pandoc.Para({pandoc.Str('*'), pandoc.Space(), pandoc.Str('*'), pandoc.Space(), pandoc.Str('*')})
  end
end
